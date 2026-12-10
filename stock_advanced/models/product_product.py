import math
from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models

ABC_CLASSES = [('a', 'A'), ('b', 'B'), ('c', 'C')]
XYZ_CLASSES = [('x', 'X'), ('y', 'Y'), ('z', 'Z')]


class ProductProduct(models.Model):
    _inherit = 'product.product'

    stock_adv_abc = fields.Selection(
        ABC_CLASSES, string='ABC Class', company_dependent=True, copy=False,
        help='A: products making up the first share of consumption value (default 80%), '
             'B: the next share (up to 95%), C: the rest.')
    stock_adv_xyz = fields.Selection(
        XYZ_CLASSES, string='XYZ Class', company_dependent=True, copy=False,
        help='Demand variability (coefficient of variation of monthly consumption). '
             'X: steady, Y: variable, Z: irregular or no demand.')
    stock_adv_usage_value = fields.Float(
        'Consumption Value', company_dependent=True, copy=False, digits='Product Price',
        help='Value of quantities delivered or consumed during the last classification period.')
    stock_adv_daily_usage = fields.Float(
        'Avg. Daily Usage', company_dependent=True, copy=False, digits=(16, 4))
    stock_adv_classified_on = fields.Date('Classified On', company_dependent=True, copy=False)

    # ------------------------------------------------------------------
    # Consumption helpers
    # ------------------------------------------------------------------
    @api.model
    def _stock_adv_outgoing_by_month(self, company, date_from, warehouse=None):
        """Return {product_id: {month(date): qty}} of quantities that left internal
        locations to customers or production since ``date_from``."""
        self.env['stock.move'].flush_model(['state', 'date', 'product_qty', 'product_id', 'company_id',
                                            'location_id', 'location_dest_id'])
        self.env['stock.location'].flush_model(['usage', 'warehouse_id'])
        query = """
            SELECT m.product_id, date_trunc('month', m.date)::date, SUM(m.product_qty)
              FROM stock_move m
              JOIN stock_location ls ON ls.id = m.location_id
              JOIN stock_location ld ON ld.id = m.location_dest_id
             WHERE m.state = 'done'
               AND m.company_id = %(company)s
               AND m.date >= %(date_from)s
               AND ls.usage = 'internal'
               AND ld.usage IN ('customer', 'production')
               {wh_clause}
          GROUP BY 1, 2
        """.format(wh_clause='AND ls.warehouse_id = %(warehouse)s' if warehouse else '')
        self.env.cr.execute(query, {
            'company': company.id, 'date_from': date_from,
            'warehouse': warehouse.id if warehouse else None,
        })
        result = defaultdict(dict)
        for product_id, month, qty in self.env.cr.fetchall():
            result[product_id][month] = qty
        return result

    # ------------------------------------------------------------------
    # ABC / XYZ classification
    # ------------------------------------------------------------------
    @api.model
    def _stock_adv_classify(self, company, days=365, a_pct=80.0, b_pct=95.0, x_cv=0.5, y_cv=1.0):
        """Classify every storable product of ``company``. Returns the number of products."""
        today = fields.Date.context_today(self)
        date_from = fields.Datetime.now() - timedelta(days=days)
        usage = self._stock_adv_outgoing_by_month(company, date_from)
        months = max(1, math.ceil(days / 30.0))

        products = self.with_company(company).search([
            ('is_storable', '=', True),
            '|', ('company_id', '=', False), ('company_id', '=', company.id),
        ])
        rows = []
        for product in products:
            series = list(usage.get(product.id, {}).values())
            total_qty = sum(series)
            value = total_qty * product.standard_price
            series += [0.0] * max(0, months - len(series))
            mean = total_qty / months
            if mean > 0:
                std = math.sqrt(sum((q - mean) ** 2 for q in series) / months)
                cv = std / mean
                xyz = 'x' if cv <= x_cv else ('y' if cv <= y_cv else 'z')
            else:
                xyz = 'z'
            rows.append((product, value, total_qty / days, xyz))

        grand_total = sum(r[1] for r in rows) or 1.0
        cumulative = 0.0
        groups = defaultdict(lambda: self.browse())
        values = {}
        for product, value, daily, xyz in sorted(rows, key=lambda r: r[1], reverse=True):
            if value <= 0:
                abc = 'c'
            else:
                # Class by the cumulative share *before* this product, so the product that
                # crosses the threshold still belongs to the higher class.
                share = cumulative / grand_total * 100
                abc = 'a' if share < a_pct else ('b' if share < b_pct else 'c')
                cumulative += value
            groups[(abc, xyz)] |= product
            values[product.id] = (value, daily)

        for (abc, xyz), group in groups.items():
            group.with_company(company).write({
                'stock_adv_abc': abc, 'stock_adv_xyz': xyz, 'stock_adv_classified_on': today,
            })
        # Value and usage differ per product: write them one by one, but without tracking.
        for product in products:
            value, daily = values.get(product.id, (0.0, 0.0))
            product.with_company(company).write({
                'stock_adv_usage_value': value, 'stock_adv_daily_usage': daily,
            })
        return len(products)

    @api.model
    def _cron_stock_adv_classify(self):
        for company in self.env['res.company'].search([]):
            self.with_company(company)._stock_adv_classify(company)


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    stock_adv_abc = fields.Selection(ABC_CLASSES, 'ABC Class', compute='_compute_stock_adv_classes')
    stock_adv_xyz = fields.Selection(XYZ_CLASSES, 'XYZ Class', compute='_compute_stock_adv_classes')
    stock_adv_daily_usage = fields.Float('Avg. Daily Usage', compute='_compute_stock_adv_classes',
                                         digits=(16, 4))
    stock_adv_classified_on = fields.Date('Classified On', compute='_compute_stock_adv_classes')

    @api.depends('product_variant_ids')
    @api.depends_context('company')
    def _compute_stock_adv_classes(self):
        for template in self:
            variant = template.product_variant_ids[:1]
            template.stock_adv_abc = variant.stock_adv_abc
            template.stock_adv_xyz = variant.stock_adv_xyz
            template.stock_adv_daily_usage = variant.stock_adv_daily_usage
            template.stock_adv_classified_on = variant.stock_adv_classified_on
