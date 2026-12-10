from odoo import fields, models, tools

AGE_BUCKETS = [
    ('0_30', '0-30 days'),
    ('31_60', '31-60 days'),
    ('61_90', '61-90 days'),
    ('91_180', '91-180 days'),
    ('181_365', '181-365 days'),
    ('365', 'Over 1 year'),
]


class StockAdvAgingReport(models.Model):
    _name = 'stock.adv.aging.report'
    _description = 'Stock Aging Analysis'
    _auto = False
    _order = 'age_days desc'
    _depends = {
        'stock.quant': ['product_id', 'location_id', 'lot_id', 'company_id', 'in_date', 'quantity'],
        'stock.move': ['state', 'date', 'product_id', 'location_id', 'location_dest_id'],
        'stock.location': ['usage', 'warehouse_id'],
        'res.company': ['stock_adv_dead_days'],
    }

    product_id = fields.Many2one('product.product', 'Product', readonly=True)
    product_tmpl_id = fields.Many2one('product.template', 'Product Template', readonly=True)
    categ_id = fields.Many2one('product.category', 'Category', readonly=True)
    location_id = fields.Many2one('stock.location', 'Location', readonly=True)
    warehouse_id = fields.Many2one('stock.warehouse', 'Warehouse', readonly=True)
    lot_id = fields.Many2one('stock.lot', 'Lot/Serial', readonly=True)
    company_id = fields.Many2one('res.company', 'Company', readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    in_date = fields.Datetime('Incoming Date', readonly=True)
    age_days = fields.Integer('Age (days)', readonly=True, aggregator='max')
    age_bucket = fields.Selection(AGE_BUCKETS, 'Age', readonly=True)
    quantity = fields.Float('Quantity', digits='Product Unit', readonly=True)
    unit_cost = fields.Float('Unit Cost', readonly=True, aggregator='avg')
    stock_value = fields.Monetary('Value', readonly=True)
    last_out_date = fields.Datetime('Last Delivery/Consumption', readonly=True)
    days_since_out = fields.Integer('Days Without Movement', readonly=True, aggregator='max')
    is_dead = fields.Boolean('Dead Stock', readonly=True,
                             help='No delivery or consumption from this warehouse for longer than the '
                                  '"Dead Stock After" setting.')

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                WITH last_out AS (
                    SELECT m.product_id, ls.warehouse_id, MAX(m.date) AS last_out
                      FROM stock_move m
                      JOIN stock_location ls ON ls.id = m.location_id
                      JOIN stock_location ld ON ld.id = m.location_dest_id
                     WHERE m.state = 'done' AND ls.usage = 'internal'
                       AND ld.usage IN ('customer', 'production')
                  GROUP BY m.product_id, ls.warehouse_id
                ), base AS (
                    SELECT q.id, q.product_id, pp.product_tmpl_id, pt.categ_id, q.location_id,
                           l.warehouse_id, q.lot_id, q.company_id, q.in_date, q.quantity,
                           GREATEST(0, CURRENT_DATE - q.in_date::date) AS age_days,
                           COALESCE((pp.standard_price ->> q.company_id::text)::numeric, 0) AS unit_cost,
                           lo.last_out,
                           CURRENT_DATE - COALESCE(lo.last_out, q.in_date)::date AS days_since_out,
                           COALESCE(c.stock_adv_dead_days, 180) AS dead_days
                      FROM stock_quant q
                      JOIN stock_location l ON l.id = q.location_id
                      JOIN product_product pp ON pp.id = q.product_id
                      JOIN product_template pt ON pt.id = pp.product_tmpl_id
                      JOIN res_company c ON c.id = q.company_id
                 LEFT JOIN last_out lo ON lo.product_id = q.product_id AND lo.warehouse_id = l.warehouse_id
                     WHERE l.usage = 'internal' AND q.quantity > 0
                )
                SELECT id, product_id, product_tmpl_id, categ_id, location_id, warehouse_id, lot_id,
                       company_id, in_date, quantity, age_days, unit_cost,
                       quantity * unit_cost AS stock_value,
                       last_out AS last_out_date,
                       days_since_out,
                       days_since_out > dead_days AS is_dead,
                       CASE WHEN age_days <= 30 THEN '0_30'
                            WHEN age_days <= 60 THEN '31_60'
                            WHEN age_days <= 90 THEN '61_90'
                            WHEN age_days <= 180 THEN '91_180'
                            WHEN age_days <= 365 THEN '181_365'
                            ELSE '365' END AS age_bucket
                  FROM base
            )
        """)
