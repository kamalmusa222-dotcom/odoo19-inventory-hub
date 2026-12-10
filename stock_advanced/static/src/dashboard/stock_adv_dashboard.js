import { Component, onMounted, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formatCurrency } from "@web/core/currency";
import { Layout } from "@web/search/layout";
import { _t } from "@web/core/l10n/translation";

export class StockAdvDashboard extends Component {
    static template = "stock_advanced.Dashboard";
    static components = { Layout };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null, query: "", loading: false });
        onWillStart(() => this.load());
        onMounted(() => {
            this.timer = setInterval(() => this.load(), 120000);
        });
        onWillUnmount(() => clearInterval(this.timer));
    }

    async load() {
        this.state.loading = true;
        try {
            this.state.data = await this.orm.call("stock.adv.dashboard", "get_dashboard_data", []);
        } finally {
            this.state.loading = false;
        }
    }

    get greeting() {
        const hour = new Date().getHours();
        if (hour < 12) {
            return _t("Good morning");
        }
        if (hour < 18) {
            return _t("Good afternoon");
        }
        return _t("Good evening");
    }

    get sections() {
        const q = this.state.query.trim().toLowerCase();
        if (!q) {
            return this.state.data.sections;
        }
        return this.state.data.sections
            .map((s) => ({
                ...s,
                items: s.items.filter(
                    (i) => i.label.toLowerCase().includes(q) || (i.hint || "").toLowerCase().includes(q)
                ),
            }))
            .filter((s) => s.items.length);
    }

    onSearchKeydown(ev) {
        if (ev.key === "Enter") {
            const first = this.sections[0]?.items[0];
            if (first) {
                this.open(first.action);
            }
        } else if (ev.key === "Escape") {
            this.state.query = "";
        }
    }

    format(amount) {
        return formatCurrency(amount || 0, this.state.data.currency_id);
    }

    compact(amount) {
        const abs = Math.abs(amount || 0);
        if (abs >= 1000000) {
            return `${(amount / 1000000).toFixed(1)}M`;
        }
        if (abs >= 1000) {
            return `${(amount / 1000).toFixed(1)}k`;
        }
        return `${Math.round(amount || 0)}`;
    }

    barStyle(value, list) {
        const max = Math.max(1, ...list.map((x) => x.value));
        return `height: ${Math.max(3, Math.round((value / max) * 100))}%`;
    }

    get abcDonut() {
        const abc = this.state.data.abc || [];
        const total = abc.reduce((s, x) => s + x.count, 0);
        if (!total) {
            return "background: var(--sa-track)";
        }
        const colors = { a: "var(--sa-green)", b: "var(--sa-amber)", c: "var(--sa-slate)" };
        let acc = 0;
        const stops = abc.map((x) => {
            const from = acc;
            acc += (x.count / total) * 100;
            return `${colors[x.code]} ${from}% ${acc}%`;
        });
        return `background: conic-gradient(${stops.join(", ")})`;
    }

    get abcTotal() {
        return (this.state.data.abc || []).reduce((s, x) => s + x.count, 0);
    }

    accuracyStyle(value) {
        return `background: conic-gradient(var(--sa-accent) ${value * 3.6}deg, var(--sa-track) 0)`;
    }

    open(xmlId, extra = {}) {
        this.action.doAction(xmlId, extra);
    }

    openRecord(model, id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: model,
            res_id: id,
            views: [[false, "form"]],
        });
    }

    newRequest() {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "stock.adv.request",
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("stock_advanced.dashboard", StockAdvDashboard);
