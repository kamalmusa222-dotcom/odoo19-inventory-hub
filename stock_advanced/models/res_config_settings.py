from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    stock_adv_lead_days = fields.Integer(related='company_id.stock_adv_lead_days', readonly=False)
    stock_adv_safety_days = fields.Integer(related='company_id.stock_adv_safety_days', readonly=False)
    stock_adv_cover_days = fields.Integer(related='company_id.stock_adv_cover_days', readonly=False)
    stock_adv_history_days = fields.Integer(related='company_id.stock_adv_history_days', readonly=False)
    stock_adv_dead_days = fields.Integer(related='company_id.stock_adv_dead_days', readonly=False)
    stock_adv_count_threshold = fields.Monetary(related='company_id.stock_adv_count_threshold', readonly=False,
                                                currency_field='company_currency_id')
    company_currency_id = fields.Many2one('res.currency', related='company_id.currency_id',
                                          string='Company Currency', readonly=True)
