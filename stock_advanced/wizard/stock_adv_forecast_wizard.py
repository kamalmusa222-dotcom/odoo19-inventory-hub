from odoo import fields, models


class StockAdvForecastWizard(models.TransientModel):
    _name = 'stock.adv.forecast.wizard'
    _description = 'Compute Demand Forecast'

    warehouse_ids = fields.Many2many(
        'stock.warehouse', string='Warehouses',
        domain="[('company_id', 'in', allowed_company_ids)]",
        default=lambda self: self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)]))
    categ_ids = fields.Many2many('product.category', string='Product Categories',
                                 help='Leave empty for all products.')

    def action_compute(self):
        self.ensure_one()
        warehouses = self.warehouse_ids or self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)])
        self.env['stock.adv.forecast']._stock_adv_compute(warehouses, self.categ_ids)
        action = self.env['ir.actions.act_window']._for_xml_id('stock_advanced.action_stock_adv_forecast')
        return action
