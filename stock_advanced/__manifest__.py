{
    'name': 'Advanced Inventory Management',
    'summary': 'Demand forecast & reordering, ABC/XYZ analysis, cycle counting with barcode, '
               'internal stock requests with approval, stock aging and dead-stock analysis',
    'description': """
Advanced Inventory Management for Odoo 19
=========================================
Built on top of the standard Inventory app (stock) so it works with Sales,
Purchase, Manufacturing and Accounting.

* Inventory dashboard with live KPIs
* Demand forecast: average daily usage, days of cover, reorder point,
  suggested quantity, one-click creation of reordering rules
* ABC (value) / XYZ (demand variability) classification, monthly cron
* Cycle counting plans (by location, ABC class, category) that generate
  count sessions automatically; barcode scanning, blind counts,
  approval above a value threshold, accuracy rate, printable count sheet
* Internal stock requests: any employee requests, inventory manager
  approves or rejects, internal transfer created automatically
* Stock aging report (age buckets by incoming date) and dead-stock flag
""",
    'version': '19.0.1.0.0',
    'category': 'Inventory/Inventory',
    'author': 'Kamal',
    'license': 'LGPL-3',
    'depends': ['stock', 'mail'],
    'data': [
        'security/stock_advanced_security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'data/ir_cron_data.xml',
        'views/product_views.xml',
        'views/stock_adv_forecast_views.xml',
        'views/stock_adv_cycle_plan_views.xml',
        'views/stock_adv_count_views.xml',
        'views/stock_adv_request_views.xml',
        'views/stock_adv_aging_report_views.xml',
        'views/stock_picking_views.xml',
        'views/res_config_settings_views.xml',
        'wizard/stock_adv_classify_wizard_views.xml',
        'wizard/stock_adv_forecast_wizard_views.xml',
        'wizard/stock_adv_reject_wizard_views.xml',
        'views/stock_adv_dashboard_views.xml',
        'report/stock_adv_count_report.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'stock_advanced/static/src/dashboard/*',
        ],
    },
    'installable': True,
    'application': True,
}
