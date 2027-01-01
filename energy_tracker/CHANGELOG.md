# Changelog

## 0.70.0

- **Overview: earlier months open at once.** They got slower the further back you went, as the
  app read the heat pump's readings from that month right up to today. It now reads only the
  month's own, and has past months ready in the background. After an update or restart that takes
  a few minutes; a month you reach before its turn still has to be worked out as you wait.
- **Overview: Battery export is now in what the month's electricity went on**, as on the History
  page, so the shares add up to 100%. It shows only in months when the battery sold some back.
- A month opened on the History page just after a restart could be left without the heat pump's
  SCOP. It is now filled in once that is ready.
- No other figure changes.

How to check this release: a few minutes after updating, step back through the months on the
Overview. Each should appear straight away, and its percentages add up to 100, give or take
rounding.

## 0.69.0

- **Overview: arrows to step through the months.** They are beside the month's heading, and change
  both its cost and what its electricity went on. It still opens on this month.
- The month's heading now opens the same month on the History page.
- No figure changes.

How to check this release: on the Overview, press the left arrow beside the month. The cost should
be the one the month after gave for it ("December was ..."), and match **Cost in** that month on the
History page.

## 0.68.0

- **The Panda Dashboard can use this app's figures for plugs and appliances**, day by day, so the two
  agree. Needs Panda Dashboard 0.3.188 or later.
- Nothing changes on these pages.

How to check this release: on the Panda Dashboard's Devices page, choose **Lifetime**. Each device's
cost should match **Lifetime** here, on the Devices page.

## 0.67.0

- **Plugs and appliances: a Last year column**, between This year and Lifetime. It counts from when
  each device was first recorded, if that was part-way through the year.
- No other figure changes.

How to check this release: on the Devices page, **Last year** should be the sum of that year's
months under **Month by month**.

## 0.66.1

- **Plugs and appliances: the Panda Dashboard's devices always come across.** Saving the list here
  once, even with a single device, used to stop them for good. Now whatever the dashboard has is
  added. What you change or remove here stays as you left it.
- Saving the list no longer shows "MINUTE is not defined". It had been saved all the same.
- No figure changes. Needs Panda Dashboard 0.3.187 or later.

How to check this release: open the Panda Dashboard's Devices page, then this app's. Every plug and
appliance on the dashboard should be in the table.

## 0.66.0

- **Plugs and appliances**, on the Devices page: what each smart plug and appliance used and
  cost today, this week, this month, this year and in its lifetime, and month by month.
- The hours come from Home Assistant's statistics and are kept in this app's database.
- If you have the Panda Dashboard (0.3.186 or later), its list of plugs comes across by itself
  the first time an administrator opens its Devices page. Otherwise choose them under
  **Choose plugs and appliances**.
- No other figure changes.

How to check this release: on the Devices page, **This month** and **This year** should match the
Panda Dashboard's Devices page to within a penny or two.

## 0.65.1

- **Overview, tidier year panels.** Under **Used in a year**'s total is now what it cost. The
  import has moved to **Cost in a year**, which shows how the net cost is made up: imported,
  exported, standing charge and extra income.
- The arrows that change the year are beside each panel's heading.
- No figure changes.

How to check this release: on the Overview, step **Cost in 2027** back to 2026. The lines above
the chart should add up to the net cost, and match 2026 in **Costs by year**, on the History page.

## 0.65.0

- **Self-sufficiency counts what you export.** It is now the share of what you used that your
  solar covered. Before, only import was counted, so a battery that charges at the cheap rate
  and sells some back showed 0% in most months. Changed everywhere it appears: Averages,
  Performance, the monthly and yearly reports, and Before and after an upgrade.
- **Overview, Used in a year: what it cost and what was imported.** Below the bars are the cost
  of all the electricity used, and how much was imported and what that cost.
- **Solar used at home has been removed.** It had the same fault: a battery that sells grid
  power back exports more than the panels made, which showed as 0%.
- No other figure changes.

How to check this release: on the Overview, step **Used in 2027** back to 2026. The import and
its cost should match 2026 in **Costs by year**, on the History page. In the **Yearly report**
for 2026, self-sufficiency should no longer be 0% in most months.

## 0.64.0

- **Overview: cost and electricity used by calendar year**, in place of the last 12 months. Each
  panel opens on this year and has arrows of its own to step to earlier ones.
- **Electricity used goes back as far as the readings do.** Before there were readings for
  every device, what the whole house used is shown as one bar, heat pump and car included.
- Both say when their readings began, if that was part-way through the year shown.

How to check this release: on the Overview, press the left arrow on **Cost in 2027** and on
**Used in 2027**. Each should show 2026, and the second should have a grey bar for the months
before the split by device began. The first time after updating, it can take a few minutes.

## 0.63.1

- **Rooms that lose heat: a room chosen recently is no longer left blank.** A sensor's earlier
  readings were brought in as hourly averages, too coarse to see a room cool while the radiators
  are off, so its nights before that were left out. The last ten days are now brought in from Home
  Assistant in detail, once for each room that needs it. A room still short of readings says how
  many hours it has so far.
- **Did that change help? has been removed.**

How to check this release: open Devices, Rooms that lose heat, a few minutes after updating.
Every room should have figures, or say how much of what it needs it has.

## 0.63.0

Three new sections on the Devices page, all allowing for the weather:

- **Drift watch.** The last 7 days against the 28 before them: heating and hot water
  electricity, both COPs, the always-on load, each room's temperature, the battery's efficiency
  and, if you name its sensor, the heating's water pressure. A check trips only when the change
  is big enough to matter and more than chance would give. The Panda Dashboard (next version)
  lists what trips under Attention.
- **Did that change help?** Choose a note, or a day, and the 7, 14 or 28 days before it are set
  against those after, in the same weather, with a plain answer: better, worse, or too close to
  call. Anything else you noted in those days is listed, as it could be the reason instead.
- **Rooms that lose heat.** Ranks the rooms by how fast they cool at night while the radiators
  get no heat (during a hot water reheat, say), and shows which fall behind when it is colder.
- New option `water_pressure_entity`, for the drift watch. Without it that check is left out.
- No existing figure changes.

How to check this release: open Devices. Drift watch needs about two and a half weeks of
readings, and Rooms that lose heat needs 8 hours of night-time pauses for each room; both say
what they are waiting for.

## 0.62.1

- **Overview: a year's electricity by device.** What the house, the car and the heat pump used
  over the last 12 months, with each one's share and cost, in place of **Worth a look**.
- The notice about a fixed price ending, or published prices not coming in, is back at the top
  of the first page, as it is on the others.

How to check this release: the Overview's last panel should show the total kWh with three bars.

## 0.62.0

- **A front page.** The app now opens on **Overview**: what today has cost, what is running the
  house, a chart of what has powered it today against the cheap-rate hours, this month, each
  device's cost, the heat pump's SCOP, the last 12 months, payback, and anything worth a look.
  Each panel opens the page with its detail.
- **Now is called Today**, and holds today only: live figures, the cost as a list that adds up,
  cost by device as bars, energy, and the power charts. **The month's cost has moved to
  History**, with its month buttons. Old links to a month still work.
- **A new look on every page**, to match the Panda Dashboard: the same typeface and slate
  colours, light and dark. Related figures share a panel rather than each having a box. Energy
  colours are still Sigenergy's.
- **Better on a phone.** The pages are a bar along the bottom, and every chart is drawn
  narrower with labels you can read.
- **Links to a section land on it**, open it if it was folded, and stay there while the page
  above it loads.
- Nothing is worked out differently, and what other apps read from this one is unchanged. The
  typeface comes with the app; nothing is loaded from the internet.

The version before this is kept on GitHub as the branch `classic-0.61.0`.

How to check this release: open the app. It should start on Overview, and choosing a panel's
heading should open the page behind it.

## 0.61.0

- **The Panda Dashboard can take its electricity rates from here.** `/api/tariffs` now also lists
  the past half hours whose recorded price was not the tariff's usual one (an extra cheap
  charging slot), so the dashboard prices them as they were charged. Enter a rate change here
  only: Panda 0.3.174 and later follows it. Nothing changes on this app's own pages.

## 0.60.0

- **A new half-hour price no longer empties every worked-out figure.** With a Home Assistant
  price sensor followed (`import_rate_entity`), each half hour's price made the app forget all
  the figures it keeps in memory. About every 30 minutes today's heat pump COP went blank, and
  every figure for the pages in use was worked out from scratch. 0.58.0 stopped this for the days
  kept in the database, but not for the figures in memory. Now today's price only brings up to
  date the figures that include today. A price that changes for a day already over still works
  everything out again.
- **The whole-day figures are no longer pushed out during the day.** Today's COP is kept under a
  new name every five minutes, and with 200 places the oldest figures were dropped first: by late
  afternoon that was the heat pump's own whole-day figures. The one longest unused goes now.
- Small leftovers removed (unused helpers and constants). No figures change: every page's
  answers were compared with 0.59.0 on the same database.

How to check this release: leave the Panda Dashboard's Home page open over an hour or half hour.
Today's COP should stay on the card throughout.

## 0.59.0

- **The heat pump's figures are much quicker to work out.** Splitting its use between
  heating and hot water, and finding the reheats, went through every two-minute reading
  since the modes were first collected, each time the figures were needed (on a test
  database like a year's real one: 3.9 s of 4.1, and several times that on a Home
  Assistant Green). Days that are over are now kept in the database, as the costs by device
  already were, so only the days since the last kept one are worked out: 0.57 s for the
  same figures, identical to the last decimal. They survive a restart; a day's readings
  arriving late, a new version, or changed rates, settings or cylinder size work them out
  again.

## 0.58.0

- **The heat pump's figures no longer go cold every half hour.** With a Home Assistant
  price sensor followed (`import_rate_entity`), each half hour's price is stored as it
  passes, and storing a past price made every figure kept until midnight be worked out
  again, the heat pump's COP and split among them. The next request (such as the Panda
  Dashboard's COP card, which gives up after 20 seconds) then had to wait for the whole
  history to be worked out. Now only prices and readings for days that are over do that;
  today's change no kept day.
- The heat pump's COP and split are kept ready in the background whether or not the Now
  page has been opened, as the Panda Dashboard asks for them.

## 0.57.0

- **COP electricity from the heat pump's own meter.** With `heat_pump_energy_entity` set,
  the efficiency figures (today, yesterday, months, the hot water and heating split, the
  reheats, and the meter's calibration) now take each day's kWh from the heat pump's
  meter, as the device costs already did. The smart load circuit is read every few
  seconds, so it still says *when* in the day the energy went (heating or hot water), but
  its figures are scaled to the meter's day. The circuit alone overstated the heat pump: it
  also carries whatever else shares the port, such as an EV charger's own standby, which
  the charger's energy counter leaves out (9 Dec 2026: 6.7 kWh on the circuit against
  5.9 kWh on the heat pump's meter). Today is scaled by the meter up to its latest reading.
  Days the meter does not cover from their start keep the circuit; days the circuit
  missed use the meter alone. Kept day figures are worked out again.
- The app's and the lock file's version numbers had been left at 0.55.0.

## 0.56.0

- **Heat meter.** New options `heat_meter_heating_entity` and `heat_meter_hot_water_entity`
  take a heat meter's lifetime kWh of heat for space heating and for hot water (for
  example Home Assistant integrals of the heat output worked out from the heat pump's own
  flow rate and water temperatures). Whole days the meter covers use the heat it measured,
  not the model; today so far does too.
- **The meter calibrates the days before it.** With 10 kWh of heating electricity on
  metered days, eta (the share of the ideal efficiency) comes from the meter, and with
  3 kWh of hot water electricity, the hot water COP does. The earlier, modelled months are
  then worked out from how the heat pump really performs, and a month's or a year's SCOP
  joins the measured and modelled days. Shown as "metered" on the Devices page.
- Days with a hole in the meter's readings, or a meter reset, are left out; small falls
  (defrosts taking heat back) count against the day.

## 0.55.0

- **Import can be priced from a Home Assistant price sensor.** For tariffs that add cheap
  times at short notice, such as E.ON Next Drive Smart's extra charging slots (the whole
  house gets the cheap rate during one), set `import_rate_entity` to a sensor giving the
  price right now in pounds per kWh. Every half hour is then priced at what that sensor
  showed, recorded from Home Assistant's history every 15 minutes, so costs and the money
  pages count slot time as cheap. `/api/tariffs` marks such periods `live_rates`, so Panda
  Dashboard prices car charging sessions from the same sensor. Half hours with nothing
  recorded (before the sensor existed, or beyond Home Assistant's history) use the rates
  you typed in, as before.
- **Planned slots are priced ahead.** With `smart_slot_schedule_entity` (a sensor whose
  `schedule` attribute lists `{start, end}` slots) and `smart_slot_rate_entity`, half hours
  in a planned slot are stored at the slot rate before they happen, and replaced by what
  the price sensor really showed once they pass. A slot that is cancelled is dropped.
- The day rate and cheap rate used for savings and Performance stay those of the rates you
  typed in, so a cheap slot doesn't change what "peak" means.

### How to check this release

1. In the add-on's **Configuration** tab set `import_rate_entity` (e.g.
   `sensor.eon_import_rate_now`), and optionally the two slot entities. Restart the app.
2. Within a minute the log shows no "Could not record prices" warning, and **Settings →
   Tariff rates** prices any planned slot hours at the slot rate.
3. After a slot, the hours it covered show at the cheap rate in today's and yesterday's
   costs.

## 0.54.0

- **The Now page no longer stalls every five minutes.** The month's cost by device walks
  the whole month, and was worked out again every five minutes inside the page's own
  refresh, which waited for it before drawing anything: the tiles froze for about a second
  on a fast PC, several on a Home Assistant Green. It is now worked out again in the
  background, and the page is given the last one straight away. Every refresh now takes
  under a tenth of a second.
- **The tiles and today's cost no longer wait for the month.** The month's cost is asked
  for alongside them and drawn when it comes, and the charts are asked for as soon as the
  tiles are drawn.
- **The battery's size is worked out once a day and stored.** Every page asks for it as it
  opens; it looked through 90 days of charging the first time after each restart. A size
  entered for the planner is used as before.

### How to check this release

1. Open Now and watch it for six or seven minutes: the tiles and Cost today update every
   ten seconds without a pause, including at the five-minute marks.
2. Restart the add-on and open Now: the tiles and Cost today appear first; Cost this month
   may follow a moment later.
3. Money → Planner: the battery size is the same as before.

## 0.53.0

- **The Now page no longer waits for the heat pump's figures.** Today's cost asked for the
  heat pump's COP, which needs Heat pump and the weather worked out over all its history:
  about 4 seconds on a fast PC with a year of readings, several times that on a Home
  Assistant Green. After a restart, a change of settings or every so often when the kept
  figures had aged, the whole Now page waited for it. Now today's cost comes straight back
  (under a tenth of a second) and the COP tile follows once the figures are ready.
- **Whole-day figures are worked out once a day, not every ten minutes.** Heat pump and the
  weather was worked out afresh in the background every ten minutes although it only
  covers days that are over, keeping the processor busy for tens of seconds at a time on a
  small machine and slowing every page meanwhile. It, Averages, Performance, more panels
  and Before and after an upgrade are now kept until midnight, or until something they
  depend on changes (rates, settings, or readings arriving late for an earlier day).
- **History keeps periods that are over.** Stepping back through past days, weeks, months
  and years no longer works each one out again; the current period is kept for a minute.
- **The heat pump's hot water split is quicker.** Each half hour looked through every
  catch-up spell and every flow climb in the whole history; it now finds the few that meet
  it directly. Heat pump and the weather is about a fifth quicker, and the figures are
  unchanged.

### How to check this release

1. Restart the add-on, then open Now: the page and today's cost appear straight away. The
   **Heat pump COP today** tile may be missing at first and appear within a minute or two.
2. Open History, choose Year and step back a year with ‹ and forward again: the second
   time it shows at once.
3. Devices → Heat pump and the weather shows the same figures as before the update.

## 0.52.0

- **History shows what each device cost over the period, one card each.** Under the
  period's totals, **Cost by device** has a card for the house load, the EV charger, the heat
  pump (or other smart load) and battery export when any was sold: the cost, the kWh, its
  share of the total and the average price per kWh. It works for a day, week, month or year
  and follows the arrows. The figures are the days already worked out for Running costs by
  device, added up, so the two pages agree and the cards cost almost nothing to show; they
  load alongside the chart, so neither waits for the other.

### How to check this release

1. History → Week: under the five tiles there is a **Cost by device** row with a card for
   House load and Heat pump (and EV charger if one is set up).
2. History → Month, this month: the cards' costs match this month's line under Devices →
   Running costs by device (open the year to see the month).
3. Step back with ‹ to before the device readings began: the cards disappear; on the period
   they began in, the note says "From …, when the device readings begin."

## 0.51.2

- **The Setup page no longer fails now and then while the database is busy.** It shows the
  database size, and SQLite can remove its write-ahead log file between the tracker seeing
  it and reading its size, which made the page fail with a server error. A file that has
  just gone now counts as nothing.

## 0.51.1

- **A reheat whose readings froze ends where they froze.** SmartThings sometimes stops
  sending just as a reheat ends, so the hot water mode reads "on" until the integration is
  reloaded. On 11 Nov 2026 the reheat ended at 04:38 and the mode read on until 05:30: 0.8
  kWh of heating was counted as hot water (2.2 kWh, not 1.4), and the hot water COP came
  out a third too low. In a real reheat the tank or the flow changes every minute or two,
  so where neither changed for 10 minutes or more up to the end of a hot water run, the
  reheat is taken to have ended at the last change. The electricity after it counts as
  heating, without the frozen flow temperature. Days already recorded are put right too.

### How to check this release

1. Now → Cost today on a day this happened (11 Nov 2026): the **Heat pump COP today**
   tile's hot water figure rises, and its heating kWh grows by what the hot water lost.
2. Devices → Heat pump and the weather → Heat generated → Daily, as a table: that day's hot
   water electricity is about 1.4 kWh, not 2.2.

## 0.51.0

- **The hot water heat allows for where the tank sensor sits.** The sensor reads part-way up
  the cylinder, and after showers it reads the cold water that has risen past it while the
  top is still hot. Counting the whole tank as rising from that reading overstated the heat:
  on 10 Nov 2026 it gave 8.4 kWh and a COP of 5.4 for a 62-minute reheat on 1.55 kWh.
  - **Tank sensor height** (% from the bottom): the tank is taken in two layers about the
    sensor, the bottom running down to the mains temperature, the top still at the last
    reheat's peak. The 10 Nov reheat comes to 6.3 kWh, COP 4.1; the booster-assisted one on
    9 Nov to 7.5 kWh on about 3.3 kWh, COP 2.3.
  - **Heat pump most output** (kW): no reheat is credited with more than this for as long as
    it ran. At 5 kW the 10 Nov reheat comes to 5.2 kWh, COP 3.3.
  - **Mains water temperature**: optional; a typical one for the time of year otherwise.
  - Without these, the whole tank counts as before.

### How to check this release

1. Devices → Heat pump and the weather → the survey form: there are **Tank sensor height**,
   **Heat pump most output** and **Mains water temperature** fields. Enter 40 and 5 and save.
2. Estimated SCOP: the note says the hot water heat is "taken in two layers about the tank
   sensor at 40% of its height" and capped at 5 kW.
3. The hot water COP falls from about 5.3 to about 3.3 to 4 for booster-free reheats, and
   the **Heat pump COP today** tile follows it.

## 0.50.0

- **The heating estimate comes from your design SCOP, not the hot water reheats.** The
  heating model's share of the ideal efficiency was learned from the reheats, but both
  sides of that sum are unreliable: a cylinder sensor low in the tank overstates the heat,
  and the flow reading often freezes during a reheat (29 °C all through one on 10 Nov 2026,
  as the tank went from 21.5 to 50.5 °C). So it usually fell back to a typical 45%.
  - Enter the **design SCOP** and the new **Design flow temperature** it is for (both on an
    MCS certificate). The share is worked back from them the way SCOP is rated, over the
    standard's average climate: 3.78 at 50 °C, with a -3.4 °C design outdoor temperature,
    gives 56%, or a heating COP of about 4.8 at a 35 °C flow and 7 °C outside.
  - Or enter a **Heating efficiency share** yourself (from a heat meter, say), which takes
    precedence. Without either, the typical 45% stays.
- **The hot water COP comes from the latest 10 reheats only**, so a change to the heat pump
  shows within days. Before, every reheat since the modes were first collected counted, and
  weeks of booster-heater reheats outweighed the newer ones.

### How to check this release

1. Devices → Heat pump and the weather → the survey form: there are **Design flow
   temperature** and **Heating efficiency share** fields. Enter the design flow (50, say)
   beside the design SCOP and save.
2. Estimated SCOP: the note under the table says the heating is modelled at about 56% of the
   ideal efficiency "from the design SCOP at its flow temperature". Heating SCOP rises from
   about 4.0 to about 4.5 to 5 on mild days.
3. Hot water COP: "Measured from 10 reheats", and it rises as reheats without the booster
   heater replace the old ones.

## 0.49.1

- **A hot water COP above 5 is no longer thrown away.** A reheat that came out above 5.0
  was taken as a bad reading, and the day showed the pooled hot water COP of all the
  reheats instead. With the booster heater kept out of a reheat (a longer booster delay),
  a COP of 5 to 6 is real: on 10 Nov 2026 a 250 litre cylinder went from 21.5 to 50.5 °C
  on about 1.6 kWh, a COP of about 5.3, and the tile showed the pooled 3.22. The limit is
  now 7, the same as for heating.

### How to check this release

1. Now → Cost today: on a day with a reheat that did not use the booster, the **Heat pump
   COP today** tile's hot water figure matches that reheat's own COP (the cylinder's rise
   × litres × 0.001163 ÷ the kWh), not the pooled figure in the Estimated SCOP box.
2. Devices → Heat pump and the weather → Estimated SCOP: the hot water COP rises as
   booster-free reheats are added.

## 0.49.0

- **Bedrooms at night** in Room comfort and balance. Tick **Bedroom** beside each bedroom
  under **Rooms and target** and set a **night target** (19 °C by default) and band. Night
  is the hours outside the comfort hours (22:00 to 07:00 by default).
  - A new **Bedrooms at night** choice above the section shows the bedrooms only, at night,
    against the night target: average, the share of hours in the night band, too cold and
    too warm, the warmest bedroom, and the daily, weekly, monthly and yearly averages.
    Each night belongs to the day it starts on, and counts once it is over.
  - In the comfort hours view, a **Bedrooms too warm at night** tile shows the last 7
    nights at a glance.
  - Before, every room was judged against the daytime target, so a bedroom getting too
    warm overnight (the heat pump pre-heating on the cheap night rate) did not show.

### How to check this release

1. Devices → Room comfort and balance → Rooms and target: each room has a **Bedroom** box,
   and there are **Bedrooms at night** and **Night band** fields. Tick the bedrooms, set
   the night target you sleep best at, and save.
2. A **Bedrooms too warm at night** tile appears beside the others.
3. Choose **Bedrooms at night** above the section: only the bedrooms are listed. Last
   night counts once it is past 07:00. A bedroom that warmed to about 23 °C overnight shows
   as too warm, and its highest reading matches the overnight peak in Home Assistant.

## 0.48.2

- **The History tiles have colour**, like the cost tiles on the Now page: a stripe in the
  colour each figure has on the charts. Solar generated is yellow, Used purple, Imported
  the grid's blue, Exported green and Net cost the accent blue. Extra income and Net cost
  after income keep their colours.

### How to check this release

1. History: each tile above the chart has a coloured stripe along its top, matching the
   chart's bars (Solar, Used, Imported, Exported) and the Now page's Cost today tiles.
2. Switch to the dark theme: the stripes use the lighter dark-theme colours.

## 0.48.1

- **"Net after income" is now "Net cost after income"** on the Cost today, month and
  History tiles, the Costs by year column and the chart title, and in the notes. Only the
  wording changed; the figure and the API field (`net_after_income_gbp`) are the same.

### How to check this release

1. On a day with extra income, the tile after Extra income reads "Net cost after income".
2. History → Costs by year with extra income: the last column and the chart title say
   "Net cost after income".

## 0.48.0

- **Axle events in History.** For the day, week, month or year being viewed, History shows
  **Extra income** and **Net after income** tiles beside Net cost when there was extra
  income in that period. Recorded Axle events are shaded on the chart; hovering a shaded
  bar shows the event's times, the kWh exported and its payment (or "still to be
  measured"). With a single event in the period, the line under the chart describes it.

### How to check this release

1. History → Day, step back to a day with an Axle event: the Extra income and Net after
   income tiles appear after Net cost, and the hour(s) of the event are shaded on the chart.
2. Hover a shaded hour: the tooltip lists the event, for example "Axle export event 17:00
   to 18:00: 3.2 kWh, £3.20 (estimated)". The line under the chart says the same.
3. Switch to Week or Month: the event's day is shaded, and the tiles cover the whole period.
4. Step to a day with no event or extra income: no extra tiles and nothing shaded.

## 0.47.0

- **Axle income on the Now page.** Cost today and the month's cost get two more tiles on
  days with extra income: **Extra income** (Axle events and anything entered under Money →
  Extra income) and **Net after income** (the net cost less that income). Before, an Axle
  event only showed under Money and Costs by year, so the Now page made an event day look
  dearer than it was. Net cost is unchanged.
- An event not yet measured (still to come, running, or finished under five minutes ago)
  is shown as "still to be measured" under Extra income; a measured event is marked as an
  estimate until the real payment is entered.

### How to check this release

1. Now → Cost today, on a day with an Axle event: after the Saved by off-peak tile there
   are **Extra income** and **Net after income** tiles. Net after income is Net cost so far
   less Extra income.
2. Before the event has been measured, the Extra income note says "1 event still to be
   measured"; a few minutes after it ends the amount appears, marked as estimated.
3. The month's cost shows the same two tiles with the month's income. Step back to a month
   with no extra income: the two tiles are not shown.
4. Money → Extra income: correct the event's amount; the Now page tiles follow within a
   refresh.

## 0.46.3

- **The Heat generated table folds away**, like the room averages table: it is under
  "Show as a table" below the chart, folded by default. Whether it is open is remembered on
  this device. The Daily / Weekly / Monthly / Yearly buttons still switch it.

### How to check this release

1. Devices → Heat pump and the weather → Heat generated: the chart shows, and the table is
   folded under "Show as a table".
2. Open it, switch between Daily and Monthly: the table follows. Reload the page: it stays
   open. Fold it and reload: it stays folded.

## 0.46.2

- **The table under the room averages chart folds away.** In Room comfort and balance, the
  table of averages below the chart is now under **Show as a table**, folded by default.
  Whether it is open is remembered on this device.

### How to check this release

1. Devices → Room comfort and balance: below the chart there is a **Show as a table** line
   instead of the table. Click it: the table opens, and switches with the Daily, Weekly,
   Monthly and Yearly buttons as before.
2. Reload the page: the table stays open (or folded) as you left it.

## 0.46.1

- **Rooms show up as soon as their readings arrive.** After saving new rooms under Room
  comfort and balance, the section said it was waiting for readings for up to ten minutes,
  because the figures worked out at the moment of saving (before any readings) were kept.
  Now, once a new room's first readings and its history from Home Assistant are in, the
  figures are worked out again straight away.

### How to check this release

1. Devices → Room comfort and balance → Rooms and target: add a room (or remove one, save,
   and add it back) and save. Within a minute, reload the page: the room's figures and
   history are there, without waiting ten minutes.

## 0.46.0

- **Room comfort and balance** (Devices page). Choose a temperature sensor for each room,
  and a humidity sensor where there is one, under **Rooms and target**, with the
  temperature you aim for, a comfort band either side of it and your comfort hours. No
  restart is needed: the rooms are read from the next poll, and the history Home Assistant
  already has for those sensors is brought in once, so the monthly and yearly figures fill
  in straight away.
  - Tiles for the last 7 days: the house average, the share of room-hours in the comfort
    band, the spread between the warmest and coldest rooms, and the coldest room.
  - A table room by room: now, average, lowest, highest, against the house average, the
    share of hours in the band, too cold and too warm, and humidity.
  - **Daily, Weekly, Monthly and Yearly averages**: a chart of each room against the
    shaded comfort band, and a table with each room, the house average, the spread, the
    share in the band and the outdoor temperature. The choice is remembered on this device.
  - **Comfort hours** or **All day**: leave out the night, when the heating is set back.
- The rooms are included in **Backup and restore**, and their old readings are thinned like
  the others.

### How to check this release

1. Devices → **Room comfort and balance**: it asks for rooms. Open **Rooms and target**,
   add a row per room (Office, Kitchen, the bedroom, Living room, Rosie's bedroom,
   Upstairs), start typing in the sensor boxes and pick each room's temperature and
   humidity sensors from the list. Set the target to 22 and save.
2. Within a minute or so (the next poll), reload: tiles and the room table appear. "Now"
   should match each sensor in Home Assistant. The add-on's log says how many earlier
   readings were brought in for each sensor.
3. Click Daily, Weekly, Monthly and Yearly: the chart and table change, newest first in the
   table. A month's figure should be about the sensor's monthly average in Home
   Assistant's history graph (comfort hours only: switch to **All day** to compare
   like with like). Reload: the chosen period is kept.
4. Settings → **Backup and restore** → Download: `comfort` is under settings.

## 0.45.0

Three new sections.

- **Before and after an upgrade** (History page). Enter the day the system changed (more
  panels, a new inverter) under **The upgrade**, with the panels' size before and after if
  you like. The 30, 60 or 90 days before it are set against the same after it: solar, use,
  import, export, self-sufficiency, net cost and outdoor temperature, per day. Solar is
  compared allowing for the season: each day is set against how much sun a cloudless sky
  gives on that date at your latitude (read from Home Assistant's home zone), so a darker
  month after a November upgrade is not counted against it. The sunniest fifth of days are
  also compared on their own, as a check less affected by cloud. Until the day comes, it
  says how many days from before are ready.
- **Supply headroom** (Devices page). From the minute-by-minute power readings of the last
  `detail_days`: the highest import and the headroom left under your main fuse (entered
  under **Your supply**), the minutes spent above 90% of it, the busiest half hour of the
  last year, and the eight highest moments split into the heat pump, the EV charger, the
  battery charging and the rest of the house. **Through the day** shows each hour's highest
  import and a typical day's, against the supply's limit. With the export limit entered, it
  shows how often exports were held at the limit.
- **Overnight charge** (Devices page). For each day, from the end of the cheap window to the
  start of the next: how full the battery was, how low it fell and when, what was bought at
  a dearer rate after it reached its reserve, and the charge level that would have just
  lasted. Days are marked as ran short, spare or about right, and a tile gives the level
  that would have been enough on four days in five. Last 30 days, 90 days or 12 months,
  with month by month for the longer periods. The battery's reserve is worked out from the
  readings, or can be entered under **Battery reserve**.
- The new settings are included in **Backup and restore**.

### How to check this release

1. History → **Before and after an upgrade**: with no day entered it asks for one. Enter a
   day in the future under **The upgrade** and save: it says how many days from before
   that day are ready to compare with. (After the upgrade, enter the real day.)
2. Enter a past day instead (a month ago, say): tiles and a table appear. The "Solar" row
   should match the Averages for those weeks roughly, and the hint should give your
   latitude "from Home Assistant's home zone" (about 50.9° for Whiteley) once the add-on
   has polled after updating.
3. Devices → **Supply headroom**: enter your main fuse (and 3.68 kW export limit, or your
   own) under **Your supply**. The highest import should be about the highest grid import
   you have seen on the Power Metrics Chart over the last 30 days; the parts of each peak
   should look right for that time (the car charging overnight, say).
4. Devices → **Overnight charge**: "Charged to" should be about the battery level at 06:00
   on the Now page's chart; "Lowest" about the lowest before midnight. Open **Day by day**:
   days the battery emptied in the evening are marked "Ran short".
5. Settings → **Backup and restore** → Download: the file has `upgrade`, `supply` and
   `overnight` under settings once they have been saved.

## 0.44.2

A health check of the app, with these fixes:

- **Collecting can no longer stop for good.** A poll that failed in a way nobody had
  foreseen (a sensor in an odd state, say) used to end the collector quietly: the
  dashboard carried on showing the last readings while nothing new came in until the
  add-on was restarted. Now any failure is logged in full and the next poll goes ahead as
  usual. The same goes for fetching published prices.
- **`/healthz` says when a poll last went through** (`last_poll_seconds_ago`), so a stall
  can be spotted.
- **Long-range figures are a little quicker to work out**: each day's rates are looked up
  once rather than for every half hour, and Performance no longer sets up each day's row
  afresh for every half hour. Performance takes about a quarter less time after a restart
  or a change of rates; the Yearly report a little less. The figures are unchanged.
- The add-on build uses a fixed minor release of uv rather than the latest, so an update
  cannot be broken by a new uv release.
- The user guide said Octopus's price list was only contacted for the tariff lookup; it is
  also read every few hours while a tariff follows published prices.
- A test that failed when run between 11 pm and midnight (UTC) now passes at any time.

### How to check this release

1. After updating, the add-on's log shows collecting as usual, with no new errors.
2. Open `/healthz` through the add-on (or check from the Claude Code session on the Green
   with `curl` against the add-on): `last_poll_seconds_ago` is a small number, below a
   minute with the default 30-second polling, and goes back down after each poll.
3. History → Yearly report and Performance show the same figures as before the update.
4. Settings: nothing has changed.

## 0.44.1

- **The SCOP chart's Design and Predicted labels no longer overlap.** When the design SCOP
  and the predicted SCOP are close (3.78 and 3.78, say), their labels at the right of the
  chart were drawn on top of each other. They are now moved apart, the higher one above.

### How to check this release

1. Devices → Heat pump and the weather → Estimated SCOP, any period: the "Design" and
   "Predicted" labels at the right of the chart can both be read, one above the other.

## 0.44.0

- **A chart of the estimated SCOP**, in Devices → Heat pump and the weather → Estimated
  SCOP. Daily, Weekly (the default), Monthly and Yearly buttons, as for Heat generated, show
  the SCOP (all the heat over all the electricity, standby included), the heating SCOP and
  the hot water COP over time. Hover a period for its figures. The design SCOP, if entered
  under Your heat pump's details, is drawn as a dashed line. The choice is remembered on
  this device.
- **A predicted SCOP for the year**: a new tile, and a dashed line on the chart. It is the
  heat predicted for the year (from Heat generated) over the electricity predicted for the
  year, fitted against the weather the same way: days with figures as they are, the rest
  from their temperatures, so the winter still to come is allowed for. Like the heat prediction, it needs 14 days of figures and some
  heating weather.

### How to check this release

1. Devices → Heat pump and the weather → Estimated SCOP: a **Predicted SCOP** tile, and
   Daily / Weekly / Monthly / Yearly buttons above a chart.
2. Monthly: each month's points should match the SCOP, Heating SCOP and Hot water COP
   columns for that month in the table below (to within rounding).
3. Yearly: this year's point matches the year row in the table; the dashed "Predicted"
   line matches the tile.
4. The tile's "kWh of heat" should match the Predicted tile under Heat generated.
5. Reload the page: the chosen period is kept.

## 0.43.0

- **Heat generated**, in Devices → Heat pump and the weather, under Estimated SCOP. Tiles
  for yesterday, the last 7 days, this month and this year so far, and a **prediction for
  the whole year**. Daily, Weekly, Monthly and Yearly buttons switch a chart (hot water
  and heating stacked) and a table with the heat, its split, the electricity and the COP.
  The choice is remembered on this device. The heat is the same estimate the SCOP figures
  already make (there is no heat meter); today is left out until it is over.
- The prediction fits each day's heat to how cold it was over the last year (a daily
  amount for hot water and mild days, plus so much per degree day below 15.5 °C). Days of
  the year that already have a figure count as they are; every other day is predicted from
  its own outdoor temperature if one was read, the same date in an earlier year if not,
  and otherwise a typical southern England month. A range is given for how well the fit
  matches. It needs 14 days of figures and some heating weather first.

### How to check this release

1. Devices → Heat pump and the weather: under Estimated SCOP there is a **Heat generated**
   box. Yesterday's heat should match yesterday's COP × its electricity in the Estimated
   SCOP box, roughly.
2. The month's and the year's tiles should match the heat in the Estimated SCOP tiles
   (this year's tile there says "… kWh of heat from …").
3. Click Daily, Weekly, Monthly and Yearly: the chart and table change, newest first in the
   table. Reload the page: the last choice is kept.
4. Yearly shows this year's bar with a dashed outline up to the predicted total, and a
   "predicted" row in the table. The hint says how many days were predicted and where
   their temperatures came from.
5. Running costs and Estimated SCOP figures are unchanged.

## 0.42.2

- **Hot water gets the electricity it actually used.** Each half hour used to be split by
  time: if the hot water was on for 21 of its 30 minutes, it got 21/30 of the half hour's
  electricity. But a reheat draws hardest near its end (3–5 kW, against 1–2 kW for the
  heating), so part of every reheat was counted as heating. Now hot water gets the
  electricity used during its own minutes, read from the finer meter readings. On 28 Oct the
  06:00 reheat goes from about 0.5 to about 0.8 kWh; most days move a little from heating to
  hot water. Days already kept are worked out again after updating.

## 0.42.1

- **A reheat is no longer counted as heating when Samsung's mode changes go missing.**
  SmartThings sometimes stops sending the heat pump's mode changes while its temperatures
  keep coming. On the morning of 28 Oct the heat pump switched from heating to hot water at
  05:56, but Home Assistant kept showing the heating on and the water heater off until
  06:19, so the reheat was counted as heating. Space heating here never sends the flow
  above about 45 °C, while a reheat climbs it to 53–60 °C: a climb of the flow past 48 °C
  now counts as hot water whatever the mode entities say, from where the climb began
  (rising 0.2 °C a minute or faster) to where it stops rising. The half hour the flow stays
  hot afterwards while it cools is left alone.
- Not when the heating itself asked for that much. The climate entity's set temperature is
  now recorded too (`flow_target`, brought in from history once). If the heating was asking
  for 48 °C or more when the flow reached 48 °C, the climb stays heating: on 27 Oct a
  plumber set the heating to 50–64 °C to test a radiator, with the hot water off, and that
  half hour is not counted as a reheat. A hard frost asking for a hot flow is safe too.
- Days already kept are worked out again after updating, so 28 Oct is corrected too (as
  far back as the readings go).

## 0.42.0

- **View only for everyone else.** The sidebar entry now shows for every Home Assistant
  user, not just administrators. Only the people allowed by the new `edit_access` option
  (administrators and the owner by default, or just the owner, or everyone) and anyone named
  in `edit_users` can save or delete anything. Everyone else can look at every page, but the
  forms and Edit / Remove links are hidden and the app refuses changes from them.

## 0.41.1

- **Hot water is no longer lost when Samsung's readings freeze.** SmartThings sometimes
  stops sending anything for hours while Home Assistant keeps showing the last values. On
  the night of 22–23 Oct the tank read 16 °C and the water heater "off" from 23:43 to
  03:00, then the tank jumped to 56 °C: the cylinder had been reheated 01:00–02:45 (about
  3.5 kWh), but all of it was counted as heating. A jump faster than a heat pump can heat
  the cylinder (3 °C or more at over 0.6 °C a minute) straight after a frozen spell, or
  across a gap in the readings, now marks that spell as a catch-up: the heat pump's
  electricity in it counts as hot water, unless the heating was switched on.
- Days already kept are worked out again after updating, so past nights like this one are
  corrected too (as far back as the readings go).

## 0.41.0

- **Averages opens in a moment.** Each finished day's figures (energy, cost, devices, the
  weather) are now kept in the database once worked out, so opening Averages only works
  out the days since it was last opened, instead of the whole history every time. On a
  year of readings it went from about 1 second to 0.04 seconds here, and should go from up
  to 20 seconds to well under a second on a Home Assistant Green.
- **Running costs by device** keeps finished days the same way (0.7 s to under 0.02 s), and
  **Costs by year** keeps finished months (about 0.95 s to 0.3 s).
- Kept figures are worked out again by themselves when something changes them: readings
  arriving late for an earlier time (history brought in after a break, Import older
  history), published prices for half hours already past, new or changed tariff rates, the
  EV and heat pump options, and each update of the app. A day is only kept once it has
  been over for an hour.

### How to check this release

1. After updating, open History → Averages once. The first time it works out every day,
   which can take as long as before (up to about 20 seconds on a Green), and keeps them.
2. Open another page, come back to History and open Averages again (or restart the add-on
   first): it should now appear almost at once, with the same figures.
3. Devices → Running costs by device and History → Costs by year: the same figures as
   before, and quicker on the second opening.
4. Add a test tariff under Settings → Tariff rates with a start date in the past, check
   that Averages' cost per day changes to match, then remove it and check the figures
   return.

## 0.40.0

- **Gas removed**: the Gas section, its column under Costs by year and its backup entries
  are gone, and any gas bills entered in 0.39.0 are deleted. Extra income under Costs by
  year stays.
- **Quicker**, measured on a year of readings at full detail:
  - Averages works out in about a third of the time, and in a fraction of a second when
    Running costs by device has already been worked out, as both now share one set of
    day-by-day device figures instead of each working them out.
  - The last reading of each energy counter in every half hour is now kept in a small
    summary table, so figures over months and years no longer read every stored reading
    each time. Opening the History page from cold takes about 35% less time; the month's
    cost, asked for every 10 seconds on the Now page, about 85% less.
  - Heat pump and the weather only needs each day's kWh, and now works just that out.
  - The half-hour loops behind every cost figure do less work per half hour.
  - The page's script is compressed once (to about a quarter of its size) rather than for
    every visit.
- **Less work in the background**: figures over months and years (Costs by year, the
  reports, Averages, Performance, Return on investment, Compare tariffs, the planner) are
  worked out afresh every hour instead of every 10 minutes, unless something they depend on
  changes. The pages in use are remembered across a restart, so their figures are ready
  again straight after one.

### How to check this release

1. After updating, the add-on's log shows no errors. The first time a page with long-range
   figures opens it may take a few seconds, while the half-hour summary is filled in; after
   that it is quicker than before.
2. Money page: there is no Gas section. History → Costs by year: no Gas column; with extra
   income, the Extra income and Net after income columns are still there.
3. History → Averages: opens noticeably quicker than in 0.39.0, with the same figures as
   before (compare a month you noted down, if you have one).
4. Devices → Running costs by device, and the costs on the Now page, show the same figures
   as before for past months.
5. Restart the add-on, wait a minute, then open the History page: its sections should be
   ready straight away, as the page was in use before the restart.

## 0.39.0

- **Costs by year** shows **Extra income** (as a minus) and **Net after income** when there
  is extra income, such as Axle payments. A tick box above the month-by-month grid shows the
  total there instead of the electricity's net cost.
- **Gas**, on the Money page: enter gas bills by hand (dates, cost, and optionally kWh). The
  cost is spread over each bill's days and added to Costs by year as a **Gas** column, with
  the last column becoming **Total, with gas**. Optional: **This home has no gas** hides it
  and leaves gas out of the totals. Gas bills are included in the settings backup; restoring
  an older backup leaves them as they are.

### How to check this release

1. On History → Costs by year: with extra income entered, the Extra income and Net after
   income columns appear, and Net after income is the net cost less the income.
2. Under Net cost month by month, tick **Take off extra income**: the months change to the
   totals and the heading changes. The tick is remembered after reloading.
3. On Money → Gas, add a bill (say 1 to 31 January, £100, 1,000 kWh). It shows 31 days,
   £3.23 a day and 10.00p per kWh. Adding a second bill whose dates overlap it is refused.
4. Back on History → Costs by year: a Gas column appears with the January share, and the
   last column is Total, with gas. A year not fully covered by gas bills is marked *.
5. On Money → Gas, choose **This home has no gas: hide this**: the section shrinks to one
   line and the Gas column leaves Costs by year. **This home has gas** brings both back.
6. Settings → Backup and restore → Download settings: the file lists the gas bills when
   checked with **Check file**.

## 0.38.0

- **The app is now five pages** instead of one long one: **Now**, **History**, **Devices**,
  **Money** and **Settings**, linked at the top of every page. The Sections menu lists the
  pages, with the current page's sections under it.
  - Each page only loads and refreshes its own sections. The live tiles (every couple of
    seconds) only run on the Now page.
  - The look and the code are shared files your browser keeps between pages, and fetches
    again only after an update.
  - All pages share the same readings and settings.
- The figures the app works out in the background are only kept ready for pages opened in
  the last day, so the Home Assistant Green does far less work when nobody is looking. A
  page not opened for a while works its figures out when opened (a few seconds), and is
  kept ready again from then on.
- Choosing a month under Costs by year opens that month's costs on the Now page.

### How to check this release

1. Update the add-on and open Energy Tracker. The Now page should show the tiles, today's
   and the month's costs and the power charts, with the five page names in the header.
2. Open each of History, Devices, Money and Settings: every section from before should be
   on one of them (the table in the user guide lists which), with no "Could not…" messages.
3. Open **Sections** on any page: it lists all five pages and that page's sections.
4. On History, under Costs by year → Net cost month by month, choose a month: the Now page
   opens at that month's costs.
5. Fold a section on one page, then open another page and come back: it is still folded.
6. Optional, for the speed: in the add-on's **Info** tab, CPU use should drop when the page
   is closed, compared with before.

## 0.37.0

- **Heat pump COP today** tile under Cost today, and **Heat pump SCOP** for the month under
  the month's cost, each with heating and hot water apart. Estimated from the heat pump's
  modes, as in Estimated SCOP.
- **COP yesterday** tile in the Estimated SCOP box.

## 0.36.0

- **Estimated SCOP from the heat pump's modes**, for this month and this year, with a table
  by year and month. Name the entity that shows a hot water run (`hot_water_mode_entity`,
  such as Samsung's `water_heater.heat_pump`) and the one that shows heating is on
  (`heating_mode_entity`, such as `climate.heat_pump_indoor1`, whose current temperature is
  the flow temperature), and enter the cylinder's litres under Your heat pump's details.
  - The electricity is split exactly into hot water, heating and standby by the mode at
    the time.
  - Hot water heat is measured from each reheat's temperature rise; heating heat is
    modelled from the flow and outdoor temperatures, calibrated on those reheats.
  - Days before the modes were collected are estimated from the heat pump's total, so the
    year goes back as far as its readings.
- The heat pump split tile and Today by device use the modes when they are there.
- The heat loss survey is now optional; its figures are labelled Survey SCOP.

## 0.35.0

- Heating and hot water are now **measured** when the hot water cylinder's temperature
  sensor is named in the new `hot_water_tank_entity` option: half hours in which the tank
  heats up count as hot water. Used by the Heat pump split tile and the estimated SCOP. Days
  the tank readings don't cover are estimated as before. The tank's recent history is
  brought in from Home Assistant on start.
- Today by device shows the heat pump's heating and hot water in kWh.
- Temperatures up to 100 °C are accepted, for a hot water tank.

## 0.34.0

- **Estimated SCOP** under Heat pump and the weather: enter the figures from your heat loss
  survey and the tracker estimates the heat your home needed from how cold each day was,
  divided by the electricity the heat pump used for heating, by month and winter. With the
  survey's degree days and design SCOP, it also shows the yearly heat need and the
  electricity that would take.
- The heat pump tiles show their units small, so the figures fit.

## 0.33.1

- Heat pump and the weather could disappear for good if it had been folded, as it stayed
  hidden until opened but could not be opened while hidden. It is now shown until it is
  known that there is no heat pump, and shows any error rather than vanishing.

## 0.33.0

- New **Averages** section: everything per day, by month or by year, so periods of any
  length compare fairly. Used, house load, EV charger, heat pump, solar, import, export,
  self-sufficiency, net cost and outdoor temperature. Tiles compare the last 30 days with
  the 30 before and the same time last year, with weekdays against weekends and the
  busiest and quietest days.

## 0.32.6

- The Battery charge tile shows the kWh left in the battery and a bar of how full it is.

## 0.32.5

- "Where it's going" and "Today by device" now list house load, EV charger, then heat pump,
  the same order as Cost by device.

## 0.32.4

- The note shown when a tariff has no VAT now just says so, without suggesting 5%: VAT on
  electricity can be 0%.

## 0.32.3

- The cost tiles have coloured stripes: net cost, import, export credit, standing charge
  and saved by off-peak.
- When a tariff has no VAT set, the cost sections say so.

## 0.32.2

- Cost by device: each device's kWh is now worked out over the whole day, so the house load
  matches Today by device. Before, half hours where a slowly reporting meter (such as a
  heat pump's through SmartThings) seemed to use more than the house did could add about a
  kWh a day to the house load.

## 0.32.1

- New **Battery export** in cost by device and Running costs by device: what it cost to
  store electricity that was later sold back to the grid from the battery. Before, that
  cost was counted against nothing, so the devices fell well short of the import cost in
  months with export events.
- Cost by device percentages are now of the total, battery export included.
- Running costs by device lists house load, EV charger, heat pump, then battery export, in
  the same order as the tiles.

## 0.32.0

- New option `heat_pump_energy_entity`: the heat pump's own energy meter (such as a
  Samsung heat pump's, through SmartThings). The heat pump's use is then taken from it
  rather than the smart load circuit, everywhere device figures appear, and **Import older
  history** brings in its past readings from Home Assistant.

## 0.31.6

- Device figures now start from when every device counter was being read. Before, months
  before the smart load sensor was switched on showed the heat pump as using nothing and
  counted its use as house load.

## 0.31.5

- Removed the "true cost" figures from the heat pump tiles, to keep cost by device simple.

## 0.31.4

- "Rest of house" is now called "House load" throughout.
- Cost by device runs house load, EV charger, heat pump, then the heat pump split.

## 0.31.3

- Cost by device: the heat pump, EV charger and rest of the house tiles come first, then
  one split tile for the heat pump's heating and hot water.

## 0.31.2

- Heating and Hot water are back under today's and the month's cost, as tiles beside the
  heat pump, each with its energy and true cost.

## 0.31.1

- Removed the heat pump table (heating, hot water and true cost) from under today's and
  the month's cost. The heat pump's tile still shows its true cost.

## 0.31.0

- Device costs now follow the energy through the battery, half hour by half hour: grid
  power at that half hour's price, battery power at what charging the battery cost, solar
  free. A car charged overnight costs the night rate, and the house run from the battery by
  day carries the cost of charging it. Used for cost by device, Running costs by device and
  the heat pump's true cost (which now counts solar stored in the battery too).
- Without battery readings, the old way (each day's import cost shared by use) is used.

## 0.30.0

- The heat pump's cost, under today's and the month's cost, is split into heating and hot
  water, and given a **true cost**: its import cost plus the export payment given up on the
  solar it used.

## 0.29.0

- Cost today and the month's cost show the import cost by device: the heat pump (or other
  smart load), the EV charger and the rest of the house, with the energy each used and its
  share. The three add up to the Import figure.

## 0.28.1

- The **Sections** menu links to the user guide, the overview page and what's new, so
  help is a click away while using the app. They open on GitHub in a new tab.

## 0.28.0

- Extra income is sorted into **regular** (Axle's monthly payments and events) and
  **one-off** (a referral bonus, say). Each entry shows which it is and can be changed with
  Edit. Existing entries are sorted for you: anything from or described as Axle is regular.
- Return on investment carries only regular income forward in its projection, unaffected
  by panel or battery ageing and price changes. One-off income still counts towards what
  has been saved.
- New setting: **Regular income of at least (£ a month)**, such as Axle's £10 minimum, so
  the projection never assumes less.

## 0.27.1

- Faster: each section is fetched only when it is scrolled near, so the top of the page
  appears first. Opening the page from cold asks for about a third as much.
- Faster: figures that are a little old are shown at once and brought up to date in the
  background, instead of making the page wait. The yearly report and the panels estimate
  are now prepared in the background too, and everything is prepared again straight after
  a change rather than on the next visit.
- Faster: the half-hour arithmetic behind the long-range figures does less repeated work.

## 0.27.0

- Heat pump and the weather: each day's heat pump use plotted against the outdoor
  temperature, with how much more it uses for each degree colder, its use on warm days
  (mostly hot water) and kWh per degree day for each month and winter, so winters can be
  compared fairly whatever the weather.
- The outdoor temperature is read from Home Assistant's weather entity, or from a sensor
  named in the new `outdoor_temperature_entity` option. Earlier temperatures Home Assistant
  already holds are brought in once.

## 0.26.0

- Performance: "Would more panels, or a bigger inverter, pay?" estimates the yearly gain
  from 1 to 4 kWp more panels, what the inverter limit would cost, and the payback time.

## 0.25.0

- Return on investment: "Also compare with" draws a second savings line, with its own
  projection and break-even date, against another tariff such as the standard variable rate.
- Tariffs can follow the published prices of any Octopus import tariff, not just Agile. A
  variable tariff such as Flexible Octopus then uses each past price at the time it applied.

## 0.24.0

- Notes: pin a note to a day ("new tariff", "heat pump serviced"). Notes show as markers on
  the history and return on investment charts, and are included in backups.
- Yearly report: "Hide costs" leaves out everything about money, for sharing.

## 0.23.1

- Return on investment: the line from your bills is projected forward too, with its own
  break-even date and profit at the end of the chart.

## 0.23.0

- Return on investment: a second savings line, and a tile, worked out from your bills
  wherever you have them, to set beside the tracker's own costing.

## 0.22.2

- The Battery health section has been removed.

## 0.22.1

- Alerts have been removed. The app is back to only ever reading from Home Assistant.

## 0.22.0

- The colours of Sigenergy's app are now used throughout: solar yellow, consumption purple,
  grid lilac-blue and battery cyan, on the tiles, the history chart and the consumption
  breakdown as well as the Power Metrics Chart.
- Each tile has a stripe in the colour its figure has on the charts.

## 0.21.0

- Yearly report: a calendar year on one page, beside the year before, with a line for each
  month and a print button.
- Backup and restore: download everything you have entered as one file, and restore it
  here or on another install.

## 0.20.2

- Alerts: removed the "no readings for an hour" alert.

## 0.20.1

- Alerts: removed the "no solar by midday" and "battery capacity dropped" alerts. Battery
  health is still shown on the page.

## 0.20.0

- Alerts: a notification through Home Assistant, to your phone and into Home Assistant's
  own notifications, when the battery does not charge in the cheap
  period, or too much is bought at the dearer rate. Off until you turn it on.
- Battery health: usable capacity, efficiency and full cycles, with the trend month by
  month.

## 0.19.0

- Tariff switch planner: the last twelve months on another tariff, month by month, beside
  what you paid.
- Charging plan: when the battery and the car would charge on that tariff, and how often
  the battery would run out before its next cheap time.
- Rate reminders: give a fixed-price deal its end date and the page reminds you a month
  before; it also says when half-hourly prices could not be fetched.

## 0.18.0

- Payback is now called Return on investment.
- A progress bar shows how much of the cost has been paid back and the amount remaining.
- The chart runs on past break-even (20 years after install unless changed) and shades the
  profit above the system cost, with a tile for the projected profit at the end.

## 0.17.3

- Consumption breakdown chart: point at it to see each part's power at that moment.

## 0.17.2

- Power Metrics Chart: "Total consumption" is now "Consumption".

## 0.17.1

- Power Metrics Chart: point at it to mark a moment and see every line's exact value then.

## 0.17.0

Faster to open, and lighter while open.

- The long-range figures (costs by year, payback, comparison, performance, device costs,
  monthly summary, bill check) are worked out in the background and kept ready, so the
  page no longer waits for them.
- The tiles at the top appear first, before the heavier sections are asked for.
- A folded section is not fetched until it is opened.
- The power charts refresh every minute and the rates and yearly tables every five,
  instead of every ten seconds. Nothing is fetched while the page is in a background tab.
- The page and its data are sent compressed.

## 0.16.2

- The power flows chart is now the Power Metrics Chart, in the colours of Sigenergy's app.

## 0.16.1

- Power flows chart: the battery is drawn with discharging above zero and charging below,
  and each line has a faded fill down to zero.

## 0.16.0

- Live tiles: "Right now" and "Where it's going" follow Home Assistant as the sensors
  change, instead of waiting for the next stored reading. Nothing extra is stored.
- Tariff rates: any number of time windows (up to six) with their own prices, not just one
  cheap period.
- Half-hourly tariffs: a tariff can follow Octopus Agile's published prices, for your own
  rates and for tariffs you compare against.
- Compare tariffs: a "With charging moved" column shows each tariff with battery and car
  charging moved to its cheapest times.
- Running costs by device: what the heat pump, the EV charger and the rest of the house
  cost, by month and year.
- Bill check: rates read from a bill PDF are compared with the tracker's, and a
  correction is offered where they differ.
- Payback: a switch for whether extra income is assumed to carry on in the projection.

## 0.15.0

- Folded sections and folded bill years are now saved with the app instead of in the
  browser, so they stay folded on every device and after the browser's data is cleared.

## 0.14.0

- Charts: click a legend entry to show or hide that series, on every chart.
- Power charts: choose the last 24 hours, today, the last 7 days or the last 30 days.
- Bill check: bills are grouped under their year, and each year folds away.

## 0.13.1

- Bill check: bills are listed in date order (click the heading to reverse it), with totals
  underneath and a one-line summary of how the bills and the tracker differ overall.

## 0.13.0

- A Sections menu at the top right, always in view, to jump to any part of the page.
- Every section can be folded away by clicking its heading; what is folded is remembered.
- Form labels containing a currency symbol no longer break across several lines.

## 0.12.1

- Bill check: choose several bill PDFs at once, review what was read, and save them together.

## 0.12.0

- Bill check can read the figures from a bill PDF (E.ON Next and Octopus Energy layouts), on
  your own device, for you to check and save.

## 0.11.0

- Monthly summary: a month on one page, compared with the month before and a year earlier,
  with a print button.
- Bill check: enter a bill's figures to compare them with what the tracker measured.
- Currency: new `currency_symbol` and `currency_minor` options.
- CSV money columns are now headed `import_cost` and `export_credit`.

## 0.10.0

- Performance: self-sufficiency, solar used at home, battery efficiency and dear-rate import,
  overall and month by month.
- Would a bigger battery pay? Replays your days to estimate what extra capacity would save.

## 0.9.2

- Tidier settings forms: fields line up in every row, and the payback settings are grouped
  into cost and yearly assumptions.

## 0.9.1

- Extra income: works with the HACS "Axle VPP" integration's separate sensors, and says
  when the Axle sensors are present but unavailable.

## 0.9.0

- Extra income: record payments on top of your tariff, by hand or automatically from an
  Axle Energy event sensor. The total counts towards payback.

## 0.8.0

- History: energy and cost for any past day, week, month or year, as a chart and a table.
- Download any period as a CSV file, by half hour, hour, day or month.

## 0.7.0

- Payback: optional yearly panel ageing, battery ageing and price change, shown as a second
  break-even date and chart line beside the plain estimate.
- Payback: savings are split into what the panels alone would save and what the battery adds.

## 0.6.0

- Payback: enter what the system cost to see how much has been saved, the share paid
  back, an estimated break-even date and a chart of progress.

## 0.5.0

- Compare tariffs: see what your real usage would have cost on other tariffs, or on your
  own tariff after a price change.
- Tariffs to compare can have several time windows.
- Look up Octopus Energy's published prices to fill in a tariff.

## 0.4.0

- Readings older than `keep_years` (default 10) are now deleted, so storage has a ceiling.
- The dashboard shows how much space the stored readings take.

## 0.3.2

- Documentation: how to get an hourly export from Sigen AI for the history import.

## 0.3.1

- A credit now shows as -£12.97 instead of £-12.97.

## 0.3.0

- First public release.
- Tiles, the by-device section and the breakdown chart are left out when the EV charger or
  smart load sensors are not in Home Assistant.
- A notice is shown if no Sigenergy sensors are found.
- New options: `smart_load_label` and `ev_on_smart_load`.
