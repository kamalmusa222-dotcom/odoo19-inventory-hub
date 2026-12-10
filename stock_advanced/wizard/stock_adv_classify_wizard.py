from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class StockAdvClassifyWizard(models.TransientModel):
    _name = 'stock.adv.classify.wizard'
    _description = 'Run ABC/XYZ Classification'

    period_days = fields.Integer('Analysis Period (days)', default=365, required=True)
    a_pct = fields.Float('Class A up to (%)', default=80.0, required=True)
    b_pct = fields.Float('Class B up to (%)', default=95.0, required=True)
    x_cv = fields.Float('X if variation ≤', default=0.5, required=True,
                        help='Coefficient of variation (standard deviation / mean) of monthly demand.')
    y_cv = fields.Float('Y if variation ≤', default=1.0, required=True)

    @api.constrains('period_days', 'a_pct', 'b_pct', 'x_cv', 'y_cv')
    def _check_values(self):
        for wizard in self:
            if wizard.period_days < 30:
                raise ValidationError(_('The analysis period must be at least 30 days.'))
            if not 0 < wizard.a_pct < wizard.b_pct <= 100:
                raise ValidationError(_('Percentages must satisfy 0 < A < B ≤ 100.'))
            if not 0 < wizard.x_cv < wizard.y_cv:
                raise ValidationError(_('Variation limits must satisfy 0 < X < Y.'))

    def action_run(self):
        self.ensure_one()
        company = self.env.company
        count = self.env['product.product'].with_company(company)._stock_adv_classify(
            company, self.period_days, self.a_pct, self.b_pct, self.x_cv, self.y_cv)
        action = self.env['ir.actions.act_window']._for_xml_id('stock_advanced.action_stock_adv_product_abc')
        action['help'] = False
        action['display_name'] = _('ABC / XYZ Analysis (%s products classified)', count)
        return action
