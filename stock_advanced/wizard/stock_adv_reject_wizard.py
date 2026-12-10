from odoo import fields, models


class StockAdvRejectWizard(models.TransientModel):
    _name = 'stock.adv.reject.wizard'
    _description = 'Reject Stock Request'

    request_ids = fields.Many2many('stock.adv.request', string='Requests')
    reason = fields.Text(required=True)

    def action_reject(self):
        self.request_ids.filtered(lambda r: r.state == 'submitted')._do_reject(self.reason)
        return {'type': 'ir.actions.act_window_close'}
