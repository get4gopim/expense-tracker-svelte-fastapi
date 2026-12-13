<script lang="ts">
  export type DayAmount = { date: string; expense: string; savings: string };
  export type Slice = { name: string; total: string };

  let {
    days = [],
    label = "Daily expense and savings totals",
    currencySymbol = "₹",
    slices = [],
    pieLabel = "Breakdown by sub-category",
    showBars = true,
    showPie = false
  }: {
    days?: DayAmount[];
    label?: string;
    currencySymbol?: string;
    slices?: Slice[];
    pieLabel?: string;
    showBars?: boolean;
    showPie?: boolean;
  } = $props();

  const colors = ["#5377c8", "#27a879", "#e7a43c", "#db6d74", "#886ac7", "#48a9b5"];
  const maxAmount = $derived(Math.max(1, ...days.flatMap((day) => [Number(day.expense), Number(day.savings)])));
  const total = $derived(slices.reduce((sum, slice) => sum + Number(slice.total), 0));
  const radius = 48;
  const circumference = 2 * Math.PI * radius;
</script>

{#if showBars && days.length}
  <div class="chart-scroll">
    <svg class="bar-chart" viewBox="0 0 760 270" role="img" aria-label={label}>
      <text x="12" y="18" class="chart-axis">{currencySymbol} amount</text>
      {#each days as day, index}
        {@const slot = 700 / days.length}
        {@const baseX = 44 + index * slot}
        {@const expenseHeight = (Number(day.expense) / maxAmount) * 195}
        {@const savingsHeight = (Number(day.savings) / maxAmount) * 195}
        <rect x={baseX} y={218 - expenseHeight} width={Math.max(1, slot * 0.36)} height={expenseHeight} rx="2" fill="#c64750">
          <title>{day.date}: Expense {currencySymbol}{day.expense}</title>
        </rect>
        <rect x={baseX + slot * 0.39} y={218 - savingsHeight} width={Math.max(1, slot * 0.36)} height={savingsHeight} rx="2" fill="#209568">
          <title>{day.date}: Savings {currencySymbol}{day.savings}</title>
        </rect>
        {#if days.length <= 31}
          <text x={baseX + slot * 0.36} y="238" text-anchor="middle" class="chart-axis">{Number(day.date.slice(-2))}</text>
        {/if}
      {/each}
      <line x1="40" y1="219" x2="752" y2="219" class="chart-baseline" />
    </svg>
  </div>
  <div class="chart-legend"><span><i class="expense-key"></i>Expense</span><span><i class="savings-key"></i>Savings</span></div>
{:else if showBars}
  <p class="empty-state">No data for this period.</p>
{/if}

{#if showPie && slices.length && total > 0}
  <div class="pie-layout">
    <svg viewBox="0 0 140 140" class="pie-chart" role="img" aria-label={pieLabel}>
      <g transform="translate(70 70) rotate(-90)">
        {#each slices as slice, index}
          {@const amount = Number(slice.total)}
          {@const dash = (amount / total) * circumference}
          <circle r={radius} cx="0" cy="0" fill="none" stroke={colors[index % colors.length]} stroke-width="24"
            stroke-dasharray={`${dash} ${circumference - dash}`} stroke-dashoffset={-slices.slice(0, index).reduce((offset, item) => offset + (Number(item.total) / total) * circumference, 0)}>
            <title>{slice.name}: {currencySymbol}{slice.total}</title>
          </circle>
        {/each}
      </g>
      <text x="70" y="74" text-anchor="middle" class="pie-total">{currencySymbol}{total.toFixed(2)}</text>
    </svg>
    <ul class="pie-legend">
      {#each slices as slice, index}
        <li><i style={`background:${colors[index % colors.length]}`}></i><span>{slice.name}</span><strong>{currencySymbol}{slice.total}</strong></li>
      {/each}
    </ul>
  </div>
{:else if showPie}
  <p class="empty-state">No sub-category data for this period.</p>
{/if}
