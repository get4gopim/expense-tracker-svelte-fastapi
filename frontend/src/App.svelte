<script lang="ts">
  import { onMount } from "svelte";
  import Charts, { type Slice } from "./lib/Charts.svelte";

  type Membership = { role: "HEAD" | "MEMBER" | null; family?: { id: number; name: string } | null; request_status?: string };
  type User = { id: number; username: string; first_name: string; last_name: string; is_staff: boolean; is_superuser: boolean; membership: Membership | null };
  type Category = { id: number; name: string; reporting_type: "EXPENSE" | "SAVINGS" };
  type Option = { id: number; name: string; category_id?: number };
  type Options = { categories: Category[]; subcategories: Option[]; payment_modes: Option[]; merchants: Option[]; currency: string; currency_symbol: string };
  type Expense = { id: number; amount: string; expense_date: string; category_id: number; category_name: string; reporting_type: string; subcategory_id: number | null; subcategory_name: string | null; payment_mode_id: number | null; payment_mode_name: string | null; merchant_id: number | null; merchant_name: string | null };
  type ExpenseDraft = { amount: string; category_id: string; expense_date: string; subcategory_id: string; payment_mode_id: string; merchant_id: string };
  type DayData = { date: string; expense: string; savings: string };
  type Lookup = { id: number; name: string; active: boolean; display_order: number; reporting_type?: string; category_id?: number };
  type LookupData = { categories: Lookup[]; subcategories: Lookup[]; "payment-modes": Lookup[]; merchants: Lookup[] };
  type LookupKind = keyof LookupData;

  let path = $state(window.location.pathname);
  const lookupSections: { kind: LookupKind; label: string }[] = [
    { kind: "subcategories", label: "Sub-categories" },
    { kind: "merchants", label: "Merchants" },
    { kind: "payment-modes", label: "Payment modes" },
    { kind: "categories", label: "Categories" }
  ];
  let user = $state<User | null>(null);
  let options = $state<Options | null>(null);
  let csrf = $state("");
  let loading = $state(true);
  let busy = $state(false);
  let error = $state("");
  let notice = $state("");
  let expenses = $state<Expense[]>([]);
  let expenseOffset = $state(0);
  let expenseTotal = $state(0);
  let dailyTotals = $state({ expense: "0.00", savings: "0.00" });
  let selectedDate = $state("");
  let selectedMonth = $state(new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit" }).format(new Date()));
  let expenseDraft = $state<ExpenseDraft>({ amount: "", category_id: "", expense_date: "", subcategory_id: "", payment_mode_id: "", merchant_id: "" });
  let editingId = $state<number | null>(null);
  let authMode = $state(window.location.pathname.includes("register") ? "register" : "login");
  let familyStatus = $state<{ linked: boolean; request_status?: string | null; family_name?: string | null } | null>(null);
  let familyQuery = $state("");
  let families = $state<{ id: number; name: string }[]>([]);
  let requests = $state<{ id: number; name: string; username: string; requested_at: string }[]>([]);
  let userReport = $state<{ year: number; month: number; today_date: string; month_days: DayData[]; today: { expense: string; savings: string }; month_subcategories: Slice[]; today_subcategories: Slice[] } | null>(null);
  let familyReport = $state<{ year: number; month: number; members: { id: number; name: string; total: string; days: DayData[] }[] } | null>(null);
  let adminData = $state<LookupData | null>(null);
  let selectedLookupKind = $state<LookupKind>("subcategories");
  let newLookup = $state({ kind: "subcategories", name: "", reporting_type: "EXPENSE", category_id: "" });
  let config = $state({ currency_symbol: "₹", currency: "INR", time_zone: "Asia/Kolkata", today: "" });
  let initialized = false;

  async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    if (["POST", "PUT", "PATCH", "DELETE"].includes((init.method ?? "GET").toUpperCase())) {
      headers.set("X-CSRF-Token", csrf);
    }
    const response = await fetch(url, { ...init, headers, credentials: "same-origin" });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = typeof body.detail === "string"
        ? body.detail
        : Array.isArray(body.detail)
          ? body.detail.map((item: { field?: string; message?: string }) => `${item.field ? `${item.field}: ` : ""}${item.message ?? ""}`).join(" ")
          : "The request could not be completed.";
      throw new Error(detail);
    }
    return body as T;
  }

  async function refreshCsrf() {
    const response = await fetch("/api/csrf", { credentials: "same-origin" });
    if (!response.ok) throw new Error("Could not initialize request protection.");
    csrf = (await response.json()).csrf_token as string;
  }

  function reportError(reason: unknown) {
    error = reason instanceof Error ? reason.message : "Something went wrong. Please try again.";
  }

  async function initialize(showLoading = true) {
    if (showLoading) loading = true;
    error = "";
    try {
      if (!initialized) {
        await refreshCsrf();
        const current = await request<{ user: User | null }>("/api/auth/me");
        user = current.user;
        if (user) {
          const [loadedOptions, configuration] = await Promise.all([
            request<Options>("/api/options"),
            request<{ currency_symbol: string; currency: string; time_zone: string; today: string }>("/api/configuration")
          ]);
          options = loadedOptions;
          config = configuration;
          selectedMonth = new Intl.DateTimeFormat("en-CA", { timeZone: configuration.time_zone, year: "numeric", month: "2-digit" }).format(new Date()).slice(0, 7);
        }
      }
      if (user) {
        if (!user.membership?.role) {
          if (path === "/admin" && (user.is_staff || user.is_superuser)) await loadAdmin();
          else await loadFamilyStatus();
        } else {
          const loadedOptions = options;
          const configuration = config;
          if (!loadedOptions) throw new Error("Application options are unavailable.");
          if (!expenseDraft.category_id) {
            const firstExpense = loadedOptions.categories.find((category) => category.reporting_type === "EXPENSE");
            expenseDraft.category_id = firstExpense ? String(firstExpense.id) : "";
          }
          if (path === "/" || path === "/tracker") {
            const query = new URLSearchParams(window.location.search);
            await loadExpenses(query.get("date") || undefined);
            if (query.get("saved") === "1") notice = "Record saved.";
          }
          if (path === "/record") {
            const expenseId = new URLSearchParams(window.location.search).get("id");
            if (expenseId) {
              const { expense } = await request<{ expense: Expense }>(`/api/expenses/${encodeURIComponent(expenseId)}`);
              editingId = expense.id;
              selectedDate = expense.expense_date;
              expenseDraft = {
                amount: expense.amount,
                category_id: String(expense.category_id),
                expense_date: expense.expense_date,
                subcategory_id: expense.subcategory_id ? String(expense.subcategory_id) : "",
                payment_mode_id: expense.payment_mode_id ? String(expense.payment_mode_id) : "",
                merchant_id: expense.merchant_id ? String(expense.merchant_id) : ""
              };
            } else {
              expenseDraft = {
                amount: "",
                category_id: loadedOptions.categories.find((category) => category.reporting_type === "EXPENSE")?.id.toString() ?? "",
                expense_date: new URLSearchParams(window.location.search).get("date") || configuration.today,
                subcategory_id: "",
                payment_mode_id: "",
                merchant_id: ""
              };
            }
          }
          if (path === "/dashboard") await loadUserReport();
          if (path === "/family/requests" && user.membership.role === "HEAD") await loadRequests();
          if (path === "/family/dashboard" && user.membership.role === "HEAD") await loadFamilyReport();
          if (path === "/admin" && (user.is_staff || user.is_superuser)) await loadAdmin();
          if (path === "/family/link") window.location.replace("/");
        }
      }
      initialized = true;
    } catch (reason) {
      reportError(reason);
    } finally {
      loading = false;
    }
  }

  async function loadExpenses(day?: string, offset = 0) {
    const params = new URLSearchParams({ offset: String(offset), limit: "50" });
    if (day) params.set("day", day);
    let result = await request<{ date: string; expenses: Expense[]; total: number; offset: number; totals: { expense: string; savings: string } }>("/api/expenses?" + params.toString());
    if (result.expenses.length === 0 && offset > 0 && result.total <= offset) {
      offset = Math.max(0, offset - 50);
      params.set("offset", String(offset));
      result = await request("/api/expenses?" + params.toString());
    }
    expenses = result.expenses;
    selectedDate = result.date;
    expenseOffset = offset;
    expenseTotal = result.total;
    dailyTotals = result.totals;
    if (!editingId) expenseDraft = { ...expenseDraft, expense_date: selectedDate };
  }

  function categoriesFor(type: string) {
    return options?.categories.filter((category) => category.reporting_type === type) ?? [];
  }

  function setExpenseType(type: string) {
    const category = categoriesFor(type)[0];
    expenseDraft.category_id = category ? String(category.id) : "";
    expenseDraft.subcategory_id = "";
  }

  async function submitAuth(event: SubmitEvent) {
    event.preventDefault();
    busy = true;
    error = "";
    loading = true;
    const form = new FormData(event.currentTarget as HTMLFormElement);
    const payload = authMode === "register"
      ? {
          username: String(form.get("username")), first_name: String(form.get("first_name")),
          last_name: String(form.get("last_name")), email: String(form.get("email") ?? ""),
          password: String(form.get("password")), password_confirmation: String(form.get("password_confirmation"))
        }
      : { username: String(form.get("username")), password: String(form.get("password")) };
    try {
      const result = await request<{ user: User }>(`/api/auth/${authMode}`, { method: "POST", body: JSON.stringify(payload) });
      user = result.user;
      await refreshCsrf();
      const destination = user.is_staff || user.is_superuser ? "/admin" : user.membership ? "/" : "/family/link";
      history.pushState({}, "", destination);
      path = destination;
      initialized = false;
      await initialize();
    } catch (reason) {
      loading = false;
      reportError(reason);
    } finally {
      busy = false;
    }
  }

  async function signOut() {
    busy = true;
    error = "";
    try {
      await request("/api/auth/logout", { method: "POST", body: "{}" });
      user = null;
      window.location.href = "/accounts/login";
    } catch (reason) {
      reportError(reason);
    } finally {
      busy = false;
    }
  }

  async function saveExpense(event: SubmitEvent) {
    event.preventDefault();
    busy = true;
    error = "";
    notice = "";
    try {
      const payload = {
        amount: expenseDraft.amount,
        category_id: Number(expenseDraft.category_id),
        expense_date: expenseDraft.expense_date,
        subcategory_id: expenseDraft.subcategory_id ? Number(expenseDraft.subcategory_id) : null,
        payment_mode_id: expenseDraft.payment_mode_id ? Number(expenseDraft.payment_mode_id) : null,
        merchant_id: expenseDraft.merchant_id ? Number(expenseDraft.merchant_id) : null
      };
      await request(editingId ? `/api/expenses/${editingId}` : "/api/expenses", {
        method: editingId ? "PUT" : "POST", body: JSON.stringify(payload)
      });
      if (path === "/record") {
        const returnDate = new URLSearchParams(window.location.search).get("date") || expenseDraft.expense_date;
        window.location.href = `/?date=${encodeURIComponent(returnDate)}&saved=1`;
        return;
      }
      expenseDraft = { amount: "", category_id: categoriesFor("EXPENSE")[0] ? String(categoriesFor("EXPENSE")[0].id) : "", expense_date: selectedDate, subcategory_id: "", payment_mode_id: "", merchant_id: "" };
      editingId = null;
      notice = "Record saved.";
      await loadExpenses(selectedDate);
    } catch (reason) {
      reportError(reason);
    } finally {
      busy = false;
    }
  }

  function editExpense(expense: Expense) {
    window.location.href = `/record?id=${expense.id}`;
  }

  async function removeExpense(id: number) {
    if (!window.confirm("Delete this record? This cannot be undone.")) return;
    error = "";
    notice = "";
    try {
      await request(`/api/expenses/${id}`, { method: "DELETE" });
      notice = "Record deleted.";
      await loadExpenses(selectedDate);
    } catch (reason) {
      reportError(reason);
    }
  }

  async function loadFamilyStatus() {
    familyStatus = await request("/api/family/link");
  }

  async function createFamily(event: SubmitEvent) {
    event.preventDefault();
    const form = new FormData(event.currentTarget as HTMLFormElement);
    busy = true;
    error = "";
    try {
      await request("/api/family/create", { method: "POST", body: JSON.stringify({ name: String(form.get("name")) }) });
      window.location.href = "/";
    } catch (reason) {
      reportError(reason);
    } finally {
      busy = false;
    }
  }

  async function searchFamilies() {
    error = "";
    if (familyQuery.trim().length < 4) {
      families = [];
      return;
    }
    try {
      families = (await request<{ families: { id: number; name: string }[] }>(`/api/family/search?q=${encodeURIComponent(familyQuery.trim())}`)).families;
    } catch (reason) {
      reportError(reason);
    }
  }

  async function askToJoin(id: number) {
    error = "";
    try {
      await request(`/api/family/requests/${id}`, { method: "POST", body: "{}" });
      notice = "Request sent. The Family Head must approve it before you can access expenses.";
      await loadFamilyStatus();
    } catch (reason) {
      reportError(reason);
    }
  }

  async function loadRequests() {
    requests = (await request<{ requests: typeof requests }>("/api/family/requests")).requests;
  }

  async function decideRequest(id: number, decision: "approve" | "reject") {
    error = "";
    try {
      await request(`/api/family/requests/${id}/${decision}`, { method: "POST", body: "{}" });
      notice = `Request ${decision}d.`;
      await loadRequests();
    } catch (reason) {
      reportError(reason);
    }
  }

  async function loadUserReport() {
    const [year, month] = selectedMonth.split("-").map(Number);
    userReport = await request(`/api/dashboard/user?year=${year}&month=${month}`);
  }

  async function loadFamilyReport() {
    const [year, month] = selectedMonth.split("-").map(Number);
    familyReport = await request(`/api/dashboard/family?year=${year}&month=${month}`);
  }

  async function loadAdmin() {
    adminData = await request("/api/admin/lookups");
  }

  function selectLookupKind(kind: LookupKind) {
    selectedLookupKind = kind;
    newLookup.kind = kind;
    newLookup.name = "";
    newLookup.category_id = "";
  }

  async function saveLookup(kind: keyof LookupData, item: Lookup): Promise<boolean> {
    error = "";
    let updated = false;
    try {
      const path = kind === "subcategories"
        ? `/api/admin/lookups/subcategories/${item.id}?category_id=${encodeURIComponent(String(item.category_id ?? ""))}`
        : `/api/admin/lookups/${kind}/${item.id}`;
      await request(path, {
        method: "PUT",
        body: JSON.stringify({
          name: item.name, active: item.active, display_order: item.display_order,
          ...(item.reporting_type ? { reporting_type: item.reporting_type } : {})
        })
      });
      updated = true;
      notice = "Lookup option updated.";
      await loadAdmin();
      await loadOptions();
      return true;
    } catch (reason) {
      reportError(reason);
      return updated;
    }
  }

  async function setLookupActive(kind: keyof LookupData, item: Lookup, active: boolean) {
    const previous = item.active;
    item.active = active;
    if (!(await saveLookup(kind, item))) item.active = previous;
  }

  async function loadOptions() {
    options = await request("/api/options");
  }

  async function addLookup(event: SubmitEvent) {
    event.preventDefault();
    error = "";
    try {
      const kind = newLookup.kind;
      const body = { name: newLookup.name, active: true, display_order: 0, ...(kind === "categories" ? { reporting_type: newLookup.reporting_type } : {}) };
      const url = kind === "subcategories"
        ? `/api/admin/lookups/subcategories?category_id=${encodeURIComponent(newLookup.category_id)}`
        : `/api/admin/lookups/${kind}`;
      await request(url, { method: "POST", body: JSON.stringify(body) });
      newLookup.name = "";
      notice = "Lookup option added.";
      await loadAdmin();
      await loadOptions();
    } catch (reason) {
      reportError(reason);
    }
  }

  function monthChanged() {
    if (path === "/dashboard") void loadUserReport().catch(reportError);
    if (path === "/family/dashboard") void loadFamilyReport().catch(reportError);
  }

  onMount(() => {
    const handleClick = (event: MouseEvent) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if (!(event.target instanceof Element)) return;
      const anchor = event.target.closest("a");
      if (!anchor || anchor.target || anchor.hasAttribute("download")) return;
      const url = new URL(anchor.href);
      if (url.origin !== window.location.origin || url.hash) return;
      if (url.pathname === window.location.pathname && url.search === window.location.search) return;
      event.preventDefault();
      history.pushState({}, "", `${url.pathname}${url.search}`);
      path = url.pathname;
      void initialize(false).catch(reportError);
    };
    const handlePopState = () => {
      path = window.location.pathname;
      void initialize(false).catch(reportError);
    };
    window.addEventListener("click", handleClick);
    window.addEventListener("popstate", handlePopState);
    void initialize();
    return () => {
      window.removeEventListener("click", handleClick);
      window.removeEventListener("popstate", handlePopState);
    };
  });
</script>

<svelte:head>
  <title>Family Ledger</title>
  <meta name="description" content="Track personal expenses and savings with your family." />
</svelte:head>

{#if loading}
  <main class="loading-screen" aria-live="polite">Loading your ledger…</main>
{:else if !user}
  <main class="auth-shell">
    <section class="auth-card">
      <a class="brand brand-dark" href="/">Family Ledger</a>
      <p class="eyebrow">HOUSEHOLD FINANCES, MADE SIMPLE</p>
      <h1>{authMode === "register" ? "Create your account" : "Welcome back"}</h1>
      <p class="muted">{authMode === "register" ? "Start tracking your household finances." : "Sign in with your User ID."}</p>
      {#if error}<p class="alert error" role="alert">{error}</p>{/if}
      <form onsubmit={submitAuth} class="stack-form">
        <label>User ID<input name="username" required maxlength="254" autocomplete="username" /></label>
        {#if authMode === "register"}
          <div class="form-row">
            <label>First name<input name="first_name" required maxlength="150" autocomplete="given-name" /></label>
            <label>Last name<input name="last_name" required maxlength="150" autocomplete="family-name" /></label>
          </div>
          <label>Contact email <span class="muted">(optional)</span><input name="email" type="email" autocomplete="email" /></label>
        {/if}
        <label>Password<input name="password" type="password" required minlength="8" maxlength="128" autocomplete={authMode === "register" ? "new-password" : "current-password"} /></label>
        {#if authMode === "register"}
          <label>Confirm password<input name="password_confirmation" type="password" required minlength="8" maxlength="128" autocomplete="new-password" /></label>
        {/if}
        <button class="primary-button" disabled={busy}>{busy ? "Please wait…" : authMode === "register" ? "Create account" : "Sign in"}</button>
      </form>
      <p class="switch-auth">
        {authMode === "register" ? "Already registered?" : "New to Family Ledger?"}
        <button class="text-button" onclick={() => { authMode = authMode === "register" ? "login" : "register"; error = ""; }}>
          {authMode === "register" ? "Sign in" : "Create an account"}
        </button>
      </p>
    </section>
  </main>
{:else}
  <header class="topbar">
    <a class="brand" href="/">Family Ledger</a>
    <nav aria-label="Main navigation">
      {#if path === "/admin"}
        <a href="/admin">Admin</a>
      {:else}
        <a href="/">Expense Tracker</a>
        <a href="/dashboard">My Dashboard</a>
        {#if user.membership?.role === "HEAD"}
          <a href="/family/dashboard">Family Dashboard</a>
          <a href="/family/requests">Requests</a>
        {/if}
        {#if user.is_staff || user.is_superuser}<a href="/admin">Admin</a>{/if}
      {/if}
    </nav>
    <div class="account-menu"><span>{user.first_name} {user.last_name}</span><button class="quiet-button" onclick={signOut} disabled={busy}>Sign out</button></div>
  </header>
  <main class="page-shell">
    {#if error}<p class="alert error" role="alert">{error}</p>{/if}
    {#if notice}<p class="alert success" role="status">{notice}</p>{/if}
    {#if !user.membership?.role && !(path === "/admin" && (user.is_staff || user.is_superuser))}
      <section class="page-heading"><p class="eyebrow">FAMILY ACCOUNT LINK</p><h1>Connect to a family</h1><p class="muted">You need an approved family membership before accessing expenses or dashboards.</p></section>
      {#if familyStatus?.request_status === "PENDING"}
        <section class="panel status-panel"><h2>Request pending</h2><p>Your request to join <strong>{familyStatus.family_name}</strong> is waiting for approval from its Family Head.</p><p class="muted">You cannot view family records while the request is pending.</p></section>
      {:else if familyStatus?.request_status === "REJECTED"}
        <section class="panel status-panel"><h2>Request not approved</h2><p>Your previous request to join {familyStatus.family_name} was rejected. You can try another family or contact its head.</p></section>
      {/if}
      <div class="two-panels">
        <section class="panel"><h2>Create a family</h2><p class="muted">You will become its Family Head.</p>
          <form onsubmit={createFamily} class="stack-form"><label>Family name<input name="name" required maxlength="150" /></label><button class="primary-button" disabled={busy}>Create family</button></form>
        </section>
        <section class="panel"><h2>Find a family</h2><p class="muted">Enter at least four characters. Only family names are shown.</p>
          <label>Family name<input bind:value={familyQuery} oninput={searchFamilies} minlength="4" autocomplete="off" /></label>
          {#if familyQuery.trim().length >= 4 && families.length === 0}<p class="empty-state">No matching families found.</p>{/if}
          <ul class="family-results">{#each families as family}<li><span>{family.name}</span><button class="secondary-button" onclick={() => askToJoin(family.id)}>Request to join</button></li>{/each}</ul>
        </section>
      </div>
    {:else if path === "/family/requests"}
      <section class="page-heading"><p class="eyebrow">FAMILY MANAGEMENT</p><h1>Membership requests</h1><p class="muted">Approve only people you recognize. Membership gives access to family reporting.</p></section>
      <section class="panel">
        {#if requests.length}
          <ul class="request-list">{#each requests as joinRequest}<li><div><strong>{joinRequest.name}</strong><small>{joinRequest.username} · {new Date(joinRequest.requested_at).toLocaleDateString()}</small></div><div class="button-row"><button class="secondary-button" onclick={() => decideRequest(joinRequest.id, "reject")}>Reject</button><button class="primary-button compact" onclick={() => decideRequest(joinRequest.id, "approve")}>Approve</button></div></li>{/each}</ul>
        {:else}<p class="empty-state">There are no pending requests.</p>{/if}
      </section>
    {:else if path === "/family/dashboard"}
      {#if user.membership?.role !== "HEAD"}
        <section class="panel"><h1>Family dashboard unavailable</h1><p>Only the Family Head can view family reporting.</p></section>
      {:else}
        <section class="page-heading"><p class="eyebrow">FAMILY DASHBOARD</p><h1>{user.membership?.family?.name}</h1><p class="muted">Monthly totals and daily comparisons for every family member.</p></section>
        <label class="month-select">Reporting month<input type="month" bind:value={selectedMonth} onchange={monthChanged} /></label>
        {#if familyReport}
          <section class="panel"><h2>Monthly totals by member</h2><Charts showBars={false} showPie={true} pieLabel="Monthly totals by family member" currencySymbol={config.currency_symbol} slices={familyReport.members.map((member) => ({ name: member.name, total: member.total }))} /></section>
          {#each familyReport.members as member}<section class="panel chart-panel"><h2>{member.name}</h2><Charts label={`Daily expense and savings for ${member.name}`} currencySymbol={config.currency_symbol} days={member.days} /></section>{/each}
        {/if}
      {/if}
    {:else if path === "/dashboard"}
      <section class="page-heading"><p class="eyebrow">YOUR FINANCES</p><h1>My Dashboard</h1><p class="muted">Compare spending and savings across the month and today.</p></section>
      <label class="month-select">Reporting month<input type="month" bind:value={selectedMonth} onchange={monthChanged} /></label>
      {#if userReport}
        {@const monthExpense = userReport.month_days.reduce((sum, day) => sum + Number(day.expense), 0)}
        {@const monthSavings = userReport.month_days.reduce((sum, day) => sum + Number(day.savings), 0)}
        <div class="two-panels">
          <section class="panel"><h2>Monthly Expenses</h2><Charts showBars={false} showPie={true} currencySymbol={config.currency_symbol} slices={userReport.month_subcategories} /></section>
          <section class="panel"><h2>Current Month: Savings vs Expenses</h2><Charts showBars={false} showPie={true} pieLabel="Current month savings and expenses totals" currencySymbol={config.currency_symbol} slices={[{ name: "Expenses", total: monthExpense.toFixed(2) }, { name: "Savings", total: monthSavings.toFixed(2) }]} /></section>
        </div>
        <section class="panel chart-panel dashboard-daily-chart"><h2>Daily Expense vs Savings</h2><Charts label="Monthly daily expense and savings grouped bars" currencySymbol={config.currency_symbol} days={userReport.month_days} /></section>
      {/if}
    {:else if path === "/record"}
      <section class="page-heading record-heading">
        <div><p class="eyebrow">{editingId ? "UPDATE YOUR FINANCES" : "TRACK YOUR FINANCES"}</p><h1>{editingId ? "Edit record" : "Add a record"}</h1><p class="muted">{editingId ? "Update the details for this record." : "Enter the details for your expense or savings."}</p></div>
        <a class="secondary-button" href={`/?date=${encodeURIComponent(new URLSearchParams(window.location.search).get("date") || expenseDraft.expense_date || selectedDate)}`}>Back to tracker</a>
      </section>
      {#if options}
        <section class="panel expense-editor">
          <form onsubmit={saveExpense} class="expense-form">
            <label>Amount<input bind:value={expenseDraft.amount} type="number" min="0.01" step="0.01" required inputmode="decimal" placeholder="0.00" /></label>
            <fieldset class="type-choice"><legend>Type</legend><div class="radio-row">
              {#each options.categories as category}
                <label class:chosen={String(category.id) === expenseDraft.category_id}><input type="radio" name="category" value={category.id} checked={String(category.id) === expenseDraft.category_id} onchange={() => { expenseDraft.category_id = String(category.id); expenseDraft.subcategory_id = ""; }} />{category.name}</label>
              {/each}
            </div></fieldset>
            <label>Date<input bind:value={expenseDraft.expense_date} type="date" required /></label>
            <label>Sub-category<select bind:value={expenseDraft.subcategory_id}><option value="">None</option>{#each options.subcategories.filter((item) => item.category_id === Number(expenseDraft.category_id)) as item}<option value={item.id}>{item.name}</option>{/each}</select></label>
            <label>Payment mode<select bind:value={expenseDraft.payment_mode_id}><option value="">None</option>{#each options.payment_modes as item}<option value={item.id}>{item.name}</option>{/each}</select></label>
            <label>Merchant<select bind:value={expenseDraft.merchant_id}><option value="">None</option>{#each options.merchants as item}<option value={item.id}>{item.name}</option>{/each}</select></label>
            <div class="form-actions"><button class="primary-button" disabled={busy}>{editingId ? "Save changes" : "Add record"}</button></div>
          </form>
        </section>
      {/if}
    {:else if path === "/admin"}
      {#if !(user.is_staff || user.is_superuser)}
        <section class="panel"><h1>Administration unavailable</h1><p>Administrator access is required.</p></section>
      {:else}
        <section class="page-heading"><p class="eyebrow">ADMINISTRATION</p><h1>Manage lookup options</h1><p class="muted">Deactivate options to hide them from new records while retaining historical data.</p></section>
        {#if adminData}
          <div class="admin-layout">
            <aside class="admin-sidebar">
              <h2>Lookup options</h2>
              <nav class="admin-lookup-nav" aria-label="Lookup option types">
                {#each lookupSections as section}
                  <button type="button" class:current={selectedLookupKind === section.kind} aria-current={selectedLookupKind === section.kind ? "page" : undefined} onclick={() => selectLookupKind(section.kind)}>
                    <span>{section.label}</span><small>{adminData[section.kind].length}</small>
                  </button>
                {/each}
              </nav>
            </aside>
            <div class="admin-content">
              <section class="panel"><h2>Add to {lookupSections.find((section) => section.kind === selectedLookupKind)?.label}</h2>
                <form class="add-lookup" onsubmit={addLookup}>
                  <input bind:value={newLookup.name} required placeholder="Display name" />
                  {#if selectedLookupKind === "categories"}<select bind:value={newLookup.reporting_type} aria-label="Reporting type"><option value="EXPENSE">Expense</option><option value="SAVINGS">Savings</option></select>{/if}
                  {#if selectedLookupKind === "subcategories"}<select bind:value={newLookup.category_id} required aria-label="Parent category"><option value="">Parent category</option>{#each options?.categories ?? [] as category}<option value={category.id}>{category.name}</option>{/each}</select>{/if}
                  <button class="primary-button compact">Add</button>
                </form>
              </section>
              <section class="panel"><h2>{lookupSections.find((section) => section.kind === selectedLookupKind)?.label}</h2>
              <div class="lookup-status-groups">
                <section class="lookup-status-panel">
                  <div class="section-title"><h3>Active</h3><span>{adminData[selectedLookupKind].filter((item) => item.active).length} options</span></div>
                  <div class="lookup-list">{#each adminData[selectedLookupKind].filter((item) => item.active) as item}
                    <form class="lookup-row" onsubmit={(event) => { event.preventDefault(); void saveLookup(selectedLookupKind, item); }}>
                      <input aria-label="Name" bind:value={item.name} />
                      {#if item.reporting_type}<select aria-label="Reporting type" bind:value={item.reporting_type}><option value="EXPENSE">Expense</option><option value="SAVINGS">Savings</option></select>{/if}
                      {#if selectedLookupKind === "subcategories"}<select aria-label="Parent category" bind:value={item.category_id}>{#each options?.categories ?? [] as category}<option value={category.id}>{category.name}</option>{/each}</select>{/if}
                      <input type="number" aria-label="Display order" min="0" bind:value={item.display_order} />
                      <button class="secondary-button">Save</button>
                      <button type="button" class="text-button danger-text" onclick={() => setLookupActive(selectedLookupKind, item, false)}>Deactivate</button>
                    </form>
                  {:else}<p class="empty-state">No active options.</p>{/each}</div>
                </section>
                <section class="lookup-status-panel">
                  <div class="section-title"><h3>Inactive</h3><span>{adminData[selectedLookupKind].filter((item) => !item.active).length} options</span></div>
                  <div class="lookup-list">{#each adminData[selectedLookupKind].filter((item) => !item.active) as item}
                    <form class="lookup-row" onsubmit={(event) => { event.preventDefault(); void saveLookup(selectedLookupKind, item); }}>
                      <input aria-label="Name" bind:value={item.name} />
                      {#if item.reporting_type}<select aria-label="Reporting type" bind:value={item.reporting_type}><option value="EXPENSE">Expense</option><option value="SAVINGS">Savings</option></select>{/if}
                      {#if selectedLookupKind === "subcategories"}<select aria-label="Parent category" bind:value={item.category_id}>{#each options?.categories ?? [] as category}<option value={category.id}>{category.name}</option>{/each}</select>{/if}
                      <input type="number" aria-label="Display order" min="0" bind:value={item.display_order} />
                      <button class="secondary-button">Save</button>
                      <button type="button" class="text-button" onclick={() => setLookupActive(selectedLookupKind, item, true)}>Activate</button>
                    </form>
                  {:else}<p class="empty-state">No inactive options.</p>{/each}</div>
                </section>
              </div>
              </section>
            </div>
          </div>
        {/if}
      {/if}
    {:else}
      <section class="page-heading tracker-heading">
        <p class="eyebrow">DAILY TRACKER</p><h1>Expense Tracker</h1><p class="muted">Your records for the selected date.</p>
      </section>
      <div class="tracker-toolbar">
        <label>View date<input type="date" bind:value={selectedDate} onchange={() => { expenseOffset = 0; loadExpenses(selectedDate, 0).catch(reportError); }} /></label>
        <a class="primary-button" href={`/record?date=${encodeURIComponent(selectedDate)}`}>Add record</a>
      </div>
      <section class="panel">
        <div class="section-title"><h2>Total Spends</h2><span>{selectedDate}</span></div>
        <div class="totals-row">
          <div class="total-card"><span>Expense</span><strong class="expense-amount">{config.currency_symbol}{dailyTotals.expense}</strong></div>
          <div class="total-card"><span>Savings</span><strong class="savings-amount">{config.currency_symbol}{dailyTotals.savings}</strong></div>
          <div class="total-card"><span>Combined</span><strong>{config.currency_symbol}{(Number(dailyTotals.expense) + Number(dailyTotals.savings)).toFixed(2)}</strong></div>
        </div>
      </section>
      <section class="panel">
        <div class="section-title"><h2>Expenses &amp; Savings</h2><span>{expenseTotal} records</span></div>
        {#if expenses.length}
          <div class="table-wrap"><table><thead><tr><th>Type</th><th>Amount</th><th>Sub-category</th><th>Payment mode</th><th>Merchant</th><th><span class="sr-only">Actions</span></th></tr></thead><tbody>
            {#each expenses as expense}
              <tr><td>{expense.category_name}</td><td class:expense-amount={expense.reporting_type === "EXPENSE"} class:savings-amount={expense.reporting_type === "SAVINGS"}>{config.currency_symbol}{expense.amount}</td><td>{expense.subcategory_name ?? "Uncategorized"}</td><td>{expense.payment_mode_name ?? "—"}</td><td>{expense.merchant_name ?? "—"}</td><td><div class="button-row"><button class="text-button" onclick={() => editExpense(expense)}>Edit</button><button class="text-button danger-text" onclick={() => removeExpense(expense.id)}>Delete</button></div></td></tr>
            {/each}
          </tbody></table></div>
        {:else}<p class="empty-state">No records for this date. Add one to get started.</p>{/if}
        {#if expenseTotal > 50}<div class="pagination"><button class="secondary-button" disabled={expenseOffset === 0} onclick={() => loadExpenses(selectedDate, Math.max(0, expenseOffset - 50)).catch(reportError)}>Previous</button><span>Showing {expenseOffset + 1}–{Math.min(expenseOffset + expenses.length, expenseTotal)} of {expenseTotal}</span><button class="secondary-button" disabled={expenseOffset + expenses.length >= expenseTotal} onclick={() => loadExpenses(selectedDate, expenseOffset + 50).catch(reportError)}>Next</button></div>{/if}
      </section>
    {/if}
  </main>
{/if}

<footer class="footer">Family Ledger <span>·</span> {config.currency} · {new Date().getFullYear()}</footer>
