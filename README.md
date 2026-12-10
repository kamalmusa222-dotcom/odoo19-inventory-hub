# Inventory Hub (Advanced Inventory) for Odoo 19

`stock_advanced` is an add-on for Odoo 19's Inventory app (`stock`). Because it is built on the standard app, it works with Sales, Purchase, Manufacturing and Accounting. It ships with a full Arabic translation.

## Features

- **Inventory Hub dashboard** (OWL): the app opens on a dashboard with:
  - a search box over the menu (Enter opens the first result)
  - KPI cards: stock value, out-of-stock and critical items, suggested purchases, requests to approve, open counts, dead stock
  - menu tiles with counters, filtered by the user's rights
  - charts for stock value by age, ABC classes and count accuracy

  It supports dark mode and right-to-left languages.
- **Demand forecast and reordering**: for each product and warehouse it computes average daily usage, days of cover, reorder point, target maximum and a suggested quantity, then gives a status (out, critical, reorder, OK, overstock, no demand). One click creates or updates the standard reordering rules. The forecast is rebuilt every night.
- **ABC / XYZ classification**: ABC ranks products by consumption value, XYZ by how stable monthly demand is. It runs monthly or on demand and includes a pivot matrix. The values are stored per company.
- **Cycle counting**:
  - plans that repeat by warehouse, location, ABC class or category, and create count sessions automatically
  - barcode scanning (each scan adds one unit; lot barcodes are supported)
  - blind counts
  - manager approval above a value threshold
  - accuracy rate per session
  - printable count sheet
- **Internal stock requests**: any employee can request products. The inventory manager approves or rejects with a reason. Approval creates an internal transfer, and the requester is notified at approval and at delivery. Employees see only their own requests.
- **Stock aging and dead stock**: stock value by age bucket (from 0-30 days to over 1 year), based on the incoming date. Stock that has not moved within a period you set is flagged as dead.
- **Settings** (Inventory → Settings): demand history, default lead time, safety days, coverage target, dead-stock period and the count approval threshold.

Models use the `stock.adv.*` prefix.

## Installation

1. Copy `stock_advanced` into your addons path.
2. Update the apps list and install **Advanced Inventory Management**. It depends on `stock` and `mail`.
3. Open **Inventory Hub**. Run the classification and recompute the forecast once, or wait for the scheduled jobs.

## Tests

```
odoo -d <test_db> -i stock_advanced --test-tags=/stock_advanced --stop-after-init
```

## License

LGPL-3
