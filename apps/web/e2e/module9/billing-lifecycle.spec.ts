import { test, expect } from "@playwright/test";

const DYNAMIC_METADATA = {
  workflow_states: {
    QUOTATION: [
      {
        workflow_code: "QUOTATION",
        state_code: "DRAFT",
        display_name: "Draft",
        display_order: 1,
        color_code: "slate",
        is_terminal: false,
        locks_editing: false,
        posts_to_ledger: false,
        counts_as_outstanding: false,
        is_immutable: false,
        is_financial_terminal: false,
        allows_billing: false,
      },
      {
        workflow_code: "QUOTATION",
        state_code: "SENT",
        display_name: "Sent",
        display_order: 2,
        color_code: "blue",
        is_terminal: false,
        locks_editing: true,
        posts_to_ledger: false,
        counts_as_outstanding: false,
        is_immutable: true,
        is_financial_terminal: false,
        allows_billing: false,
      },
      {
        workflow_code: "QUOTATION",
        state_code: "ACCEPTED",
        display_name: "Accepted",
        display_order: 3,
        color_code: "emerald",
        is_terminal: false,
        locks_editing: true,
        posts_to_ledger: false,
        counts_as_outstanding: false,
        is_immutable: true,
        is_financial_terminal: false,
        allows_billing: true,
      },
    ],
    PROFORMA_INVOICE: [
      {
        workflow_code: "PROFORMA_INVOICE",
        state_code: "DRAFT",
        display_name: "Draft",
        display_order: 1,
        color_code: "slate",
        is_terminal: false,
        locks_editing: false,
        posts_to_ledger: false,
        counts_as_outstanding: false,
        is_immutable: false,
        is_financial_terminal: false,
        allows_billing: false,
      },
      {
        workflow_code: "PROFORMA_INVOICE",
        state_code: "ISSUED",
        display_name: "Issued Proforma",
        display_order: 2,
        color_code: "blue",
        is_terminal: false,
        locks_editing: true,
        posts_to_ledger: false,
        counts_as_outstanding: false,
        is_immutable: true,
        is_financial_terminal: false,
        allows_billing: true,
      },
    ],
    TAX_INVOICE: [
      {
        workflow_code: "TAX_INVOICE",
        state_code: "DRAFT",
        display_name: "Draft",
        display_order: 1,
        color_code: "slate",
        is_terminal: false,
        locks_editing: false,
        posts_to_ledger: false,
        counts_as_outstanding: false,
        is_immutable: false,
        is_financial_terminal: false,
        allows_billing: false,
      },
      {
        workflow_code: "TAX_INVOICE",
        state_code: "ISSUED",
        display_name: "Issued",
        display_order: 2,
        color_code: "emerald",
        is_terminal: false,
        locks_editing: true,
        posts_to_ledger: true,
        counts_as_outstanding: true,
        is_immutable: true,
        is_financial_terminal: false,
        allows_billing: false,
      },
    ],
    PAYMENT: [
      {
        workflow_code: "PAYMENT",
        state_code: "PENDING_VERIFICATION",
        display_name: "Pending Verification",
        display_order: 1,
        color_code: "amber",
        is_terminal: false,
        locks_editing: false,
        posts_to_ledger: false,
        counts_as_outstanding: false,
        is_immutable: false,
        is_financial_terminal: false,
        allows_billing: false,
      },
      {
        workflow_code: "PAYMENT",
        state_code: "VERIFIED",
        display_name: "Verified",
        display_order: 2,
        color_code: "emerald",
        is_terminal: false,
        locks_editing: true,
        posts_to_ledger: true,
        counts_as_outstanding: false,
        is_immutable: true,
        is_financial_terminal: false,
        allows_billing: false,
      },
    ],
    CREDIT_NOTE: [
      {
        workflow_code: "CREDIT_NOTE",
        state_code: "ISSUED",
        display_name: "Issued",
        display_order: 1,
        color_code: "emerald",
        is_terminal: true,
        locks_editing: true,
        posts_to_ledger: true,
        counts_as_outstanding: false,
        is_immutable: true,
        is_financial_terminal: true,
        allows_billing: false,
      },
    ],
    DEBIT_NOTE: [
      {
        workflow_code: "DEBIT_NOTE",
        state_code: "ISSUED",
        display_name: "Issued",
        display_order: 1,
        color_code: "emerald",
        is_terminal: true,
        locks_editing: true,
        posts_to_ledger: true,
        counts_as_outstanding: true,
        is_immutable: true,
        is_financial_terminal: true,
        allows_billing: false,
      },
    ],
    REFUND: [
      {
        workflow_code: "REFUND",
        state_code: "PENDING_APPROVAL",
        display_name: "Pending Approval",
        display_order: 1,
        color_code: "amber",
        is_terminal: false,
        locks_editing: true,
        posts_to_ledger: false,
        counts_as_outstanding: false,
        is_immutable: false,
        is_financial_terminal: false,
        allows_billing: false,
      },
      {
        workflow_code: "REFUND",
        state_code: "PROCESSED",
        display_name: "Processed",
        display_order: 2,
        color_code: "emerald",
        is_terminal: true,
        locks_editing: true,
        posts_to_ledger: true,
        counts_as_outstanding: false,
        is_immutable: true,
        is_financial_terminal: true,
        allows_billing: false,
      },
    ],
    EXPENSE: [
      {
        workflow_code: "EXPENSE",
        state_code: "APPROVED",
        display_name: "Approved",
        display_order: 1,
        color_code: "emerald",
        is_terminal: true,
        locks_editing: true,
        posts_to_ledger: false,
        counts_as_outstanding: false,
        is_immutable: true,
        is_financial_terminal: true,
        allows_billing: false,
      },
    ],
    FINANCIAL_PERIOD: [
      {
        workflow_code: "FINANCIAL_PERIOD",
        state_code: "OPEN",
        display_name: "Open",
        display_order: 1,
        color_code: "emerald",
        is_terminal: false,
        locks_editing: false,
        posts_to_ledger: true,
        counts_as_outstanding: false,
        is_immutable: false,
        is_financial_terminal: false,
        allows_billing: true,
      },
    ],
  },
  workflow_transitions: {
    QUOTATION: [
      {
        workflow_code: "QUOTATION",
        from_state_code: "SENT",
        to_state_code: "ACCEPTED",
        transition_name: "Accept Quotation",
        requires_reason: false,
      },
    ],
  },
  reasons: {
    CREDIT_NOTE: [
      {
        id: "rsn-cn-1",
        category: "CREDIT_NOTE",
        code: "TEST_CANCELLED",
        title: "Test Cancelled",
        requires_explanation: false,
      },
    ],
    DEBIT_NOTE: [
      {
        id: "rsn-dn-1",
        category: "DEBIT_NOTE",
        code: "EXTRA_QTY",
        title: "Additional Scope",
        requires_explanation: false,
      },
    ],
    REFUND: [
      {
        id: "rsn-rf-1",
        category: "REFUND",
        code: "DUPLICATE_PAYMENT",
        title: "Duplicate Payment",
        requires_explanation: false,
      },
    ],
  },
  payment_methods: [
    {
      code: "NEFT",
      display_name: "Bank Transfer",
      requires_reference: true,
      requires_bank_details: true,
      requires_cheque_details: false,
      is_online_gateway: false,
      sort_order: 1,
    },
  ],
  ageing_buckets: [
    {
      code: "0_30",
      label: "0-30 Days",
      min_days_overdue: 0,
      max_days_overdue: 30,
      color_code: "amber",
      sort_order: 1,
    },
  ],
  expense_categories: [
    {
      id: "cat-1",
      code: "CONSUMABLES",
      name: "Lab Consumables",
      requires_attachment: false,
      sort_order: 1,
    },
  ],
  collection_statuses: [
    {
      code: "REMINDER_SENT",
      display_name: "Reminder Sent",
      color_code: "blue",
      is_terminal: false,
      sort_order: 1,
    },
  ],
  document_labels: [
    {
      code: "PROFORMA_NOT_TAX_INVOICE",
      document_type: "PROFORMA_INVOICE",
      label_key: "mandatory_header_notice",
      label_text: "PROFORMA - NON TAX DOCUMENT",
      locale: "en",
      is_protected_mandatory: true,
    },
  ],
  rounding_rules: [],
  gstin_rules: [],
  financial_reports: [
    {
      report_code: "SALES_REGISTER",
      name: "Sales Register",
      description: "Issued tax invoices",
      category: "REVENUE",
      supported_exports_json: ["PDF", "XLSX", "CSV"],
      required_permission_code: "Billing:view:all",
      sort_order: 1,
    },
  ],
  ledger_transaction_types: [
    { code: "INVOICE", display_name: "Tax Invoice", normal_side: "DEBIT" },
    { code: "PAYMENT", display_name: "Payment Received", normal_side: "CREDIT" },
  ],
  laboratory_settings: {
    currency_code: "INR",
    timezone: "Asia/Kolkata",
    date_format: "DD/MM/YYYY",
    financial_year_start_month: 4,
  },
};

const DEMO_CUSTOMER_ID = "11111111-1111-4111-8111-111111111111";
const DEMO_INVOICE_ID = "22222222-2222-4222-8222-222222222222";
const DEMO_QUOTE_ID = "33333333-3333-4333-8333-333333333333";

test.describe("Module 9 Web UI: All 22 Billing Screens + Customer Billing Tabs (L9.15)", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      sessionStorage.setItem("lims_lab_access_token", "e2e-lab-token");
      localStorage.setItem("lims_lab_access_token", "e2e-lab-token");
    });

    await page.route("**/api/v1/lab/me*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: {
            id: "usr-accounts-mgr",
            email: "accounts@imperium.local",
            full_name: "Accounts Lead",
            role: "ACCOUNTS_MGR",
            role_name: "Accounts Manager",
            permissions: ["*:*:*"],
            laboratory_id: "lab-1",
            tenant_id: "ten-1",
          },
          laboratory: { id: "lab-1", name: "Imperium Testing Lab", status: "ACTIVE" },
          subscription: { status: "ACTIVE" },
        }),
      })
    );

    await page.route("**/api/v1/lab/billing/metadata/options*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(DYNAMIC_METADATA),
      })
    );

    await page.route("**/api/v1/lab/customers*", (route) => {
      const url = route.request().url();
      if (url.includes("/credit-summary")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            customer_id: DEMO_CUSTOMER_ID,
            customer_code: "C-001",
            customer_name: "Demo Client Alpha",
            currency_code: "INR",
            effective_credit_days: 30,
            credit_hold_status: "NONE",
            outstanding_balance: "1500.00",
            overdue_balance: "500.00",
            advance_balance: "0.00",
            open_pending_inward_value: "0.00",
            total_exposure: "1500.00",
            is_credit_limit_exceeded: false,
            policy_action: "WARN",
          }),
        });
      }
      if (url.includes("/invoices") || url.includes("/payments") || url.includes("/ledger")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify([]),
        });
      }
      if (url.endsWith(DEMO_CUSTOMER_ID)) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: DEMO_CUSTOMER_ID,
            customer_code: "C-001",
            name: "Demo Client Alpha",
          }),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: DEMO_CUSTOMER_ID,
              customer_code: "C-001",
              name: "Demo Client Alpha",
              status: "ACTIVE",
              is_active: true,
              created_at: "2026-10-01T00:00:00Z",
            },
          ],
          total: 1,
        }),
      });
    });

    await page.route("**/api/v1/lab/billing/**", (route) => {
      const req = route.request();
      const url = req.url();
      if (url.includes("/dashboard/kpis")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            as_of_date: "2026-11-01",
            currency_code: "INR",
            financial_year_label: "2026-27",
            month_start_date: "2026-11-01",
            fy_start_date: "2026-04-01",
            total_billed_this_month: "25000.00",
            total_billed_fy: "125000.00",
            total_tax_billed_fy: "22500.00",
            total_collected_this_month: "18000.00",
            total_collected_fy: "90000.00",
            total_credit_notes_fy: "0.00",
            total_debit_notes_fy: "0.00",
            total_refunds_fy: "0.00",
            net_ledger_receivables: "35000.00",
            total_open_invoice_outstanding: "35000.00",
            total_overdue_amount: "5000.00",
            total_advance_balance: "2000.00",
            pending_payments_count: 1,
            pending_approvals_count: 2,
            approved_expenses_fy: "12000.00",
            monthly_revenue_trend: [],
            payment_method_breakdown: [],
            ageing_buckets: [
              {
                bucket_code: "0_30",
                label: "0-30 Days",
                color_code: "amber",
                invoice_count: 2,
                amount: "5000.00",
              },
            ],
          }),
        });
      }
      if (url.endsWith("/pdf") || url.includes("/pdf?") || url.includes("/export?")) {
        return route.fulfill({
          status: 200,
          contentType: "application/pdf",
          body: "%PDF-1.4\n%E2E\n",
        });
      }
      if (url.includes(`/quotations/${DEMO_QUOTE_ID}`)) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: DEMO_QUOTE_ID,
            quotation_number: "QT-E2E-1",
            quotation_date: "2026-11-01",
            validity_date: "2026-11-30",
            customer_id: DEMO_CUSTOMER_ID,
            currency_code: "INR",
            subtotal_amount: "1000.00",
            discount_amount: "0.00",
            taxable_amount: "1000.00",
            tax_amount: "0.00",
            total_payable_amount: "1000.00",
            status: "ACCEPTED",
            requires_discount_approval: false,
            items: [
              {
                id: "qi-1",
                description: "Demo Test",
                quantity: "1",
                unit_rate: "1000.00",
                discount_amount: "0.00",
                taxable_value: "1000.00",
                tax_amount: "0.00",
                line_total: "1000.00",
              },
            ],
          }),
        });
      }
      if (url.includes(`/invoices/${DEMO_INVOICE_ID}/issue`)) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: DEMO_INVOICE_ID,
            invoice_number: "INV-E2E-1",
            draft_reference: "DRAFT-1",
            invoice_date: "2026-11-01",
            due_date: "2026-12-01",
            customer_id: DEMO_CUSTOMER_ID,
            customer_snapshot_json: { name: "Demo Client Alpha" },
            currency_code: "INR",
            subtotal_amount: "1000.00",
            discount_amount: "0.00",
            taxable_amount: "1000.00",
            cgst_amount: "0.00",
            sgst_amount: "0.00",
            igst_amount: "0.00",
            cess_amount: "0.00",
            round_off_amount: "0.00",
            total_amount: "1000.00",
            status: "ISSUED",
            is_locked: true,
            paid_amount: "0.00",
            credited_amount: "0.00",
            debited_amount: "0.00",
            outstanding_amount: "1000.00",
            derived_payment_status: "UNPAID",
            items: [],
          }),
        });
      }
      if (
        url.includes(`/invoices/${DEMO_INVOICE_ID}`) ||
        (req.method() === "POST" && url.endsWith("/invoices/draft"))
      ) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: DEMO_INVOICE_ID,
            invoice_number: null,
            draft_reference: "DRAFT-E2E-1",
            invoice_date: "2026-11-01",
            due_date: "2026-12-01",
            customer_id: DEMO_CUSTOMER_ID,
            customer_snapshot_json: { name: "Demo Client Alpha" },
            currency_code: "INR",
            subtotal_amount: "1000.00",
            discount_amount: "0.00",
            taxable_amount: "1000.00",
            cgst_amount: "0.00",
            sgst_amount: "0.00",
            igst_amount: "0.00",
            cess_amount: "0.00",
            round_off_amount: "0.00",
            total_amount: "1000.00",
            status: "DRAFT",
            is_locked: false,
            paid_amount: "0.00",
            credited_amount: "0.00",
            debited_amount: "0.00",
            outstanding_amount: "1000.00",
            derived_payment_status: "DRAFT",
            items: [],
          }),
        });
      }
      if (url.includes("/expenses/summary")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            currency_code: "INR",
            approved_count: 1,
            pending_count: 0,
            total_approved_amount: "500.00",
            scope_boundary_note: "Basic operational expense tracking only.",
          }),
        });
      }
      if (url.includes("/ledger/reconciliation")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ all_reconciled: true, total_customers_checked: 1 }),
        });
      }
      if (url.includes("/pricing/trigger-policy")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            trigger_mode: "ON_TEST_CONFIRMED",
            exclude_internal_retests: true,
          }),
        });
      }
      if (url.includes("/pricing/billable-items")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            trigger_mode: "ON_TEST_CONFIRMED",
            exclude_internal_retests: true,
            items: [],
            total: 0,
          }),
        });
      }
      if (url.includes("/reports/SALES_REGISTER")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            report_code: "SALES_REGISTER",
            report_name: "Sales Register",
            category: "REVENUE",
            currency_code: "INR",
            columns: [{ key: "invoice_number", label: "Invoice #", data_type: "text" }],
            rows: [],
            summary: {},
            row_count: 0,
          }),
        });
      }
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([]),
      });
    });

    await page.route("**/api/v1/lab/catalogue/tests*", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ items: [] }),
      })
    );
  });

  test("1. Renders Accounts Dashboard, Customer Billing Tabs, and Step-Up Invoice Flow", async ({
    page,
  }) => {
    await page.goto("/lab/billing");
    await expect(page.getByRole("heading", { name: "Accounts & Billing Dashboard" })).toBeVisible();
    await expect(page.getByText("0-30 Days")).toBeVisible();

    await page.goto(`/lab/customers/${DEMO_CUSTOMER_ID}`);
    await expect(page.getByRole("button", { name: "Ledger Statement" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Credit Controls" })).toBeVisible();

    await page.goto("/lab/billing/invoices/new");
    await page.locator("select").first().selectOption(DEMO_CUSTOMER_ID);
    await page.getByPlaceholder("Testing service description").fill("Cube Test");
    await page.getByPlaceholder("Unit Rate").fill("1000");
    await page.getByRole("button", { name: /Save & Issue Tax Invoice/i }).click();
    await expect(page.getByText("Issue Official GST Tax Invoice")).toBeVisible();
  });

  test("2. Navigates cleanly across all 22 Module 9 routes without runtime errors", async ({
    page,
  }) => {
    const routes = [
      "/lab/billing",
      "/lab/billing/pricing",
      "/lab/billing/customer-pricing",
      "/lab/billing/quotations",
      `/lab/billing/quotations/${DEMO_QUOTE_ID}`,
      "/lab/billing/proformas",
      "/lab/billing/invoices/new",
      `/lab/billing/invoices/${DEMO_INVOICE_ID}`,
      "/lab/billing/invoices",
      "/lab/billing/payments/new",
      "/lab/billing/payments/verification",
      "/lab/billing/payments/receipts",
      "/lab/billing/ledger",
      "/lab/billing/outstanding",
      "/lab/billing/credit-notes",
      "/lab/billing/debit-notes",
      "/lab/billing/refunds",
      "/lab/billing/expenses",
      "/lab/billing/vendors",
      "/lab/billing/gst-configuration",
      "/lab/billing/reports",
      "/lab/billing/audit-history",
    ];

    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    for (const r of routes) {
      await page.goto(r);
      await expect(page).not.toHaveURL(/\/login/);
      await expect(page.locator("h1").first()).toBeVisible({ timeout: 10000 });
    }
    expect(errors).toEqual([]);
  });
});
