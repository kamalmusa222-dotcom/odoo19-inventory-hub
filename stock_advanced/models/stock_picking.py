from odoo import fields, models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    stock_adv_request_id = fields.Many2one('stock.adv.request', 'Stock Request', readonly=True,
                                           index='btree_not_null', copy=False)

    def _action_done(self):
        res = super()._action_done()
        self.stock_adv_request_id.sudo()._check_done()
        return res
