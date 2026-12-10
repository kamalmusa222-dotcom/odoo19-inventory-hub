from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    stock_adv_lead_days = fields.Integer('Default Lead Time (days)', default=7)
    stock_adv_safety_days = fields.Integer('Safety Stock (days)', default=3)
    stock_adv_cover_days = fields.Integer('Coverage Target (days)', default=30)
    stock_adv_history_days = fields.Integer('Demand History (days)', default=90)
    stock_adv_dead_days = fields.Integer('Dead Stock After (days)', default=180)
    stock_adv_count_threshold = fields.Monetary(
        'Count Approval Threshold', currency_field='currency_id', default=0.0,
        help='Count sessions whose total absolute value difference exceeds this amount need '
             'inventory manager approval. 0 = every count with a difference needs approval.')
