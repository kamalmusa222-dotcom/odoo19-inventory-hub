from datetime import timedelta

from odoo import _, api, fields, models
from odoo.tools import float_round

from .product_product import ABC_CLASSES, XYZ_CLASSES

FORECAST_STATES = [
    ('out', 'Out of Stock'),
    ('critical', 'Critical'),
    ('reorder', 'Reorder'),
    ('ok', 'OK'),
    ('overstock', 'Overstock'),
    ('no_demand', 'No Demand'),
]


class StockAdvForecast(models.Model):
    _name = 'stock.adv.forecast'
    _description = 'Demand Forecast & Reorder Suggestion'
    _order = 'state_sequence, days_of_cover, product_id'
    _rec_name = 'product_id'

    product_id = fields.Many2one('product.product', 'Product', required=True, readonly=True, ondelete='cascade',
                                 index=True)
    categ_id = fields.Many2one(related='product_id.categ_id', store=True, string='Category')
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    warehouse_id = fields.Many2one('stock.warehouse', 'Warehouse', required=True, readonly=True,
                                   ondelete='cascade', index=True)
    company_id = fields.Many2one('res.company', required=True, readonly=True, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    abc_class = fields.Selection(ABC_CLASSES, 'ABC', readonly=True)
    xyz_class = fields.Selection(XYZ_CLASSES, 'XYZ', readonly=True)
    qty_on_hand = fields.Float('On Hand', digits='Product Unit', readonly=True)
    qty_incoming = fields.Float('Incoming', digits='Product Unit', readonly=True)
    qty_outgoing = fields.Float('Outgoing', digits='Product Unit', readonly=True)
    qty_forecast = fields.Float('Forecasted', digits='Product Unit', readonly=True,
                                help='On hand + incoming - outgoing.')
    history_days = fields.Integer('History (days)', readonly=True)
    qty_consumed = fields.Float('Consumed in History', digits='Product Unit', readonly=True)
    daily_usage = fields.Float('Avg. Daily Usage', digits=(16, 4), readonly=True)
    lead_days = fields.Integer('Lead Time (days)', readonly=True)
    safety_days = fields.Integer('Safety (days)', readonly=True)
    days_of_cover = fields.Float('Days of Cover', digits=(16, 1), readonly=True,
                                 help='How many days the forecasted quantity lasts at the average usage. '
                                      '9999 = no demand.')
    reorder_point = fields.Float('Reorder Point', digits='Product Unit', readonly=True,
                                 help='Daily usage x (lead time + safety days).')
    max_qty = fields.Float('Target Max', digits='Product Unit', readonly=True,
                           help='Reorder point + daily usage x coverage target.')
    suggested_qty = fields.Float('Suggested Qty', digits='Product Unit', readonly=True)
    suggested_value = fields.Monetary('Suggested Value', readonly=True)
    stock_value = fields.Monetary('Stock Value', readonly=True)
    state = fields.Selection(FORECAST_STATES, 'Status', readonly=True, index=True)
    state_sequence = fields.Integer(readonly=True)
    orderpoint_id = fields.Many2one('stock.warehouse.orderpoint', 'Reordering Rule', readonly=True)
    computed_on = fields.Datetime('Computed On', readonly=True)

    # ------------------------------------------------------------------
    @api.model
    def _stock_adv_compute(self, warehouses, categories=None):
        """(Re)build forecast rows for ``warehouses`` (all of one company or several)."""
        Product = self.env['product.product']
        now = fields.Datetime.now()
        for warehouse in warehouses:
            company = warehouse.company_id
            history = max(1, company.stock_adv_history_days or 90)
            usage = Product._stock_adv_outgoing_by_month(company, now - timedelta(days=history), warehouse)
            consumed = {pid: sum(m.values()) for pid, m in usage.items()}

            quant_products = self.env['stock.quant'].sudo()._read_group(
                [('location_id', 'child_of', warehouse.view_location_id.id),
                 ('location_id.usage', '=', 'internal'), ('quantity', '!=', 0)],
                ['product_id'])
            op_products = self.env['stock.warehouse.orderpoint'].sudo().search(
                [('warehouse_id', '=', warehouse.id)]).product_id
            product_ids = set(consumed) | {p.id for (p,) in quant_products} | set(op_products.ids)
            domain = [('id', 'in', list(product_ids)), ('is_storable', '=', True)]
            if categories:
                domain.append(('categ_id', 'child_of', categories.ids))
            products = Product.with_company(company).with_context(warehouse_id=warehouse.id).search(domain)

            self.sudo().search([('warehouse_id', '=', warehouse.id)]).unlink()
            orderpoints = {
                op.product_id.id: op for op in self.env['stock.warehouse.orderpoint'].sudo().search(
                    [('warehouse_id', '=', warehouse.id), ('product_id', 'in', products.ids)])
            }
            vals_list = []
            for product in products:
                vals_list.append(self._stock_adv_prepare_row(
                    product, warehouse, company, history, consumed.get(product.id, 0.0),
                    orderpoints.get(product.id), now))
            self.sudo().create(vals_list)
        return True

    @api.model
    def _stock_adv_prepare_row(self, product, warehouse, company, history, consumed, orderpoint, now):
        daily = consumed / history
        seller = product.seller_ids.filtered(
            lambda s: not s.company_id or s.company_id == company)[:1]
        lead = seller.delay if seller else company.stock_adv_lead_days
        safety = company.stock_adv_safety_days
        on_hand = product.qty_available
        forecast = product.virtual_available
        reorder_point = daily * (lead + safety)
        max_qty = reorder_point + daily * company.stock_adv_cover_days
        rounding = product.uom_id.rounding or 0.01
        cover = forecast / daily if daily > 0 else 9999.0

        if daily <= 0:
            state = 'no_demand' if on_hand > 0 else 'ok'
        elif on_hand <= 0:
            state = 'out'
        elif forecast < daily * lead:
            state = 'critical'
        elif forecast <= reorder_point:
            state = 'reorder'
        elif forecast > max_qty * 1.5 and forecast - max_qty > rounding:
            state = 'overstock'
        else:
            state = 'ok'
        suggested = 0.0
        if state in ('out', 'critical', 'reorder'):
            suggested = float_round(max(0.0, max_qty - forecast), precision_rounding=rounding,
                                    rounding_method='UP')
        cost = product.standard_price
        return {
            'product_id': product.id,
            'warehouse_id': warehouse.id,
            'company_id': company.id,
            'abc_class': product.stock_adv_abc,
            'xyz_class': product.stock_adv_xyz,
            'qty_on_hand': on_hand,
            'qty_incoming': product.incoming_qty,
            'qty_outgoing': product.outgoing_qty,
            'qty_forecast': forecast,
            'history_days': history,
            'qty_consumed': consumed,
            'daily_usage': daily,
            'lead_days': lead,
            'safety_days': safety,
            'days_of_cover': cover,
            'reorder_point': float_round(reorder_point, precision_rounding=rounding, rounding_method='UP'),
            'max_qty': float_round(max_qty, precision_rounding=rounding, rounding_method='UP'),
            'suggested_qty': suggested,
            'suggested_value': suggested * cost,
            'stock_value': max(on_hand, 0.0) * cost,
            'state': state,
            'state_sequence': [s[0] for s in FORECAST_STATES].index(state),
            'orderpoint_id': orderpoint.id if orderpoint else False,
            'computed_on': now,
        }

    @api.model
    def _cron_stock_adv_forecast(self):
        self._stock_adv_compute(self.env['stock.warehouse'].search([]))

    # ------------------------------------------------------------------
    def action_apply_orderpoints(self):
        """Create or update reordering rules (min = reorder point, max = target max)."""
        Orderpoint = self.env['stock.warehouse.orderpoint']
        rows = self.filtered(lambda r: r.daily_usage > 0)
        for row in rows:
            vals = {'product_min_qty': row.reorder_point, 'product_max_qty': max(row.max_qty, row.reorder_point)}
            if row.orderpoint_id:
                row.orderpoint_id.write(vals)
            else:
                row.orderpoint_id = Orderpoint.create(dict(
                    vals,
                    product_id=row.product_id.id,
                    warehouse_id=row.warehouse_id.id,
                    location_id=row.warehouse_id.lot_stock_id.id,
                    company_id=row.company_id.id,
                ))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _('%(count)s reordering rules created or updated. Skipped %(skip)s rows without demand.',
                             count=len(rows), skip=len(self) - len(rows)),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

    def action_open_orderpoints(self):
        action = self.env['ir.actions.act_window']._for_xml_id('stock.action_orderpoint')
        action['domain'] = [('id', 'in', self.orderpoint_id.ids)]
        action['context'] = {}
        return action
