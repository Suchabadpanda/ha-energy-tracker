# Energy Tracker

> **Built for Sigenergy solar and battery systems.** It reads the sensors created by the
> Sigenergy integration for Home Assistant. Other inverters will not work without editing
> the sensor list (see "Using different sensors").

## Finding your way around

The app is split into six pages, linked at the top of every page (along the bottom on a phone).
Overview is the general picture; the others are for looking further into something:

| Page | What is on it |
|---|---|
| **Overview** | How everything stands at a glance (see below) |
| **Today** | Right now, Cost today, Cost by device, Energy today, the power charts |
| **History** | History, the month's cost, Monthly summary, Yearly report, Costs by year, Averages, Performance, Before and after an upgrade |
| **Devices** | Running costs by device, Plugs and appliances, Drift watch, Rooms that lose heat, Heat pump and the weather (with the estimated SCOP and heat generated), Room comfort and balance, Supply headroom, Overnight charge |
| **Money** | Return on investment, Extra income, Bill check, Compare tariffs, Tariff switch planner |
| **Settings** | Tariff rates, Notes, Backup and restore, Older history |

Each page only loads and keeps up to date what is on it, so pages open quickly, and the live
figures only run while the Overview or Today is open. All pages read the same stored readings and
settings, so a change on one (new rates under Settings, say) shows on the others.

### The Overview

- **Today so far**: what today has cost, with the standing charge and after any extra income,
  and how much less that is than at the day rate. Beside it, what is running the house at this
  moment, live.
- **What has powered the house today**: the average power used in each half hour, split into
  solar, battery and grid, with the cheap-rate hours shaded. Extra cheap slots given that day
  are shaded too. Electricity that went into the battery is not in it until the house uses it.
  Point at the chart for the figures.
- **The month**: its net cost (after extra income), each day's, and the month before. It opens
  on this month; the arrows step back to earlier ones, as far as the readings go. Its heading
  opens the same month on the History page.
- **What the month's electricity went on**: each device's cost, as in Cost by device, for the
  month chosen beside it. **Battery export** is what it cost to store the electricity that was
  sold back to the grid from the battery, in months when some was. Months from before there
  were readings for each device aren't split.
- **Heat pump**: its SCOP this month, today and this year, and month by month. On the 1st it
  shows the month before, as only days that are over count.
- **Cost in a year**: each month's net cost, January to December, and the year's total. Green,
  below the line, earned more than it cost. It opens on this year; the arrows step to earlier
  ones. Above the chart is how the net cost is made up: what was imported and what that cost,
  less the export credit, plus the standing charge, less any extra income. With a battery that
  sells some back, more can be imported than was used.
- **Solar and battery payback**: from Return on investment.
- **Used in a year**: the electricity used by the house, the car and the heat pump, with each
  one's share and cost, and arrows of its own to change the year. Under the total is what it
  all cost, before the standing charge and any export credit. Devices can only be told
  apart from the first day there are readings for all of them. What the whole house used
  before then, heat pump and car included, is a bar of its own. Running costs by device, on
  the Devices page, has every month of the split.

A notice appears at the top when a fixed price is about to end or published prices are not
coming in, as on the other pages.

Choose a panel's heading to open the page with its detail. Panels for equipment you don't have
are left out.

### Sections

The header stays in view as you scroll. **Sections**, at the top right, lists the pages,
with the current page's sections under it: choose one to go straight to it. Click any section
heading to fold that section away, and again to bring it back; **Fold all sections** and
**Open all sections** are at the foot of the menu. What you fold is saved with the app, so
it stays folded the next time you open it, on any device or browser.

The top of the **Sections** menu also links to this user guide, the app's overview page
and the list of changes in each version. They open in a new tab, on GitHub, so they need
an internet connection.

Folding sections you rarely look at also makes a page quicker to open: nothing is
fetched for a folded section until you open it.

## How often things update

| Part of the page | Updates |
|---|---|
| Right now | Within a couple of seconds (live) |
| Today's energy and costs | Every 10 seconds |
| Power charts, this month's cost | Every minute |
| The Overview's other panels | Every 10 minutes |
| History, extra income, rates, costs by year | Every 5 minutes |
| Device costs | Every 10 minutes |
| Return on investment, performance, comparison | Every 30 minutes |

The long-range figures take a while to work out on a small machine, so the app prepares
them in the background every ten minutes and keeps them ready, so the page never waits for
them. It only does this for pages opened in the last day: a page you have not opened for a
while works its figures out when you next open it, which can take a few seconds, and they
are kept ready again from then on. Which pages are in use is remembered across a restart.
Figures over months and years are worked out afresh every hour rather than every ten
minutes, unless something they depend on changes (saving rates, say).

Figures that only cover whole days that are over (Heat pump and the weather, Averages,
Performance, more panels, and Before and after an upgrade) are worked out once a day,
after midnight, and kept until something they depend on changes: saving rates or settings,
or readings arriving late for an earlier day. So is any History period that is over;
the current one is kept for a minute. Today's cost never waits for the heat pump's figures:
straight after a restart or a change of settings, the heat pump's **COP today** is
missing for a moment and appears on a later refresh once they are ready.

Each panel on the Overview is drawn as soon as its figures arrive. The month's cost by device is worked out again every five minutes
in the background, and the page is always given the last one at once. The battery's
estimated size is worked out once a day and stored, so it is there straight after a
restart.

The months that are over (the last two years of them) are prepared in the background too,
the latest first and after everything else, so the arrows on the Overview answer at once.
After a restart or a change of rates this takes a few minutes; a month you step to before
its turn is worked out there and then, and its card is dimmed until it is ready.

To keep long-range figures quick, the app also keeps the last reading of each energy counter
in every half hour in a small summary, filled in as it is needed. The first time after an
update it is filled in from all the stored readings, which can take a few seconds.

Figures for whole days that are over (Averages, Running costs by device) and months that
are over (Costs by year) are kept in the database too, so only the days since need working
out. They are worked out again by themselves when something would change them: readings
arriving late for an earlier time, published prices for times already past, changed tariff
rates or options, and each update of the app. They can therefore be a few minutes behind; saving rates, a bill, a tariff, a note or
income works them out again straight away, in the background.

Each section is only fetched once it is scrolled near, and not at all while it is folded,
so the top of the page appears quickly. Nothing is fetched while the page is in a
background tab.

## Colours

Energy colours follow Sigenergy's own app and mean the same everywhere on the page: yellow
for solar, purple for consumption (and the house load), lilac-blue for the grid and
import, cyan for the battery, green for export, orange for the heat pump and blue for the
EV charger. Each figure has a mark in the colour of what it measures. Green and red on
their own mean cheaper or better, and dearer or a problem.

## Charts

- **Choosing what a chart shows**: each entry in a chart's legend is a switch. Click
  "Imported" to hide it, and again to bring it back; hide all but one to study a single
  series. The chart rescales to what is left. At least one series always stays on, and the
  choice is remembered on that device. This works on every chart.
- **Exact values**: point at either power chart (or touch it) to mark a moment and
  list each line's value then, with whether the grid was importing or exporting and the
  battery charging or discharging. The history chart does the same for each bar.
- **Power charts**: the selector beside **Power** sets the period for both power
  charts: the last 24 hours, today (midnight to midnight), the last 7 days or the last 30
  days. Longer periods are averaged into wider steps, so short spikes are smoothed out, and
  they refresh every five minutes instead of every ten seconds. They can only go back as
  far as readings have been collected.

## First steps

1. Start the app and open **Energy Tracker** from the sidebar.
2. On the **Settings** page, under **Tariff rates**, choose **Add or change rates** and enter your own prices. The
   rates it starts with are only an example.
3. Optional: under **Older history**, also on Settings, import earlier readings so past months have costs.

## Options

| Option | Default | Meaning |
|---|---|---|
| `poll_seconds` | 30 | How often sensors are read (10 to 3600). Lower uses more storage. |
| `backfill_days` | 10 | How far back to fill gaps from Home Assistant's history. 0 turns it off. |
| `detail_days` | 30 | How long full-detail readings are kept before being thinned to one per 5 minutes. |
| `keep_years` | 10 | Readings older than this are deleted, a day's worth each day, so storage stops growing. Costs for months older than this are no longer shown. |
| `water_pressure_entity` | (empty) | The heating circuit's water pressure sensor (bar, kPa or psi). The drift watch then looks for a slow leak. Its history starts when this is set. |
| `currency_symbol` | £ | The symbol shown before amounts of money. |
| `currency_minor` | p | The small unit prices are entered in, such as p or c. One hundred of them make one of the main unit. |
| `axle_event_entity` | sensor.axle_event | Only for the manual Axle set-up with a differently named sensor. The HACS "Axle VPP" integration is found without it. |
| `smart_load_label` | Heat pump | What is connected to the gateway's smart load port 1, as named on the dashboard. |
| `outdoor_temperature_entity` | (empty) | A temperature sensor outside, for the heat pump and the weather. Left empty, the first weather entity is used (Home Assistant sets one up for your home). |
| `heat_pump_energy_entity` | (empty) | The heat pump's own lifetime energy meter, if it has one in Home Assistant (a Samsung heat pump through SmartThings, say). When set, the heat pump's use comes from it instead of the smart load circuit, and **Import older history** can bring in its past readings. Its efficiency (COP) figures use the meter's kWh too; a smart load circuit, if read, only says when in the day the energy was used (heating or hot water). |
| `hot_water_tank_entity` | (empty) | The hot water cylinder's temperature sensor. Its reheats tell the heat pump's hot water from its heating. |
| `hot_water_mode_entity` | (empty) | An entity that is on (anything but `off`) only while the heat pump heats the hot water, such as Samsung's `water_heater.heat_pump`. Splits its electricity into hot water and heating exactly. |
| `heating_mode_entity` | (empty) | An entity that is `heat` while space heating is switched on, such as `climate.heat_pump_indoor1`. Its `current_temperature` is read as the flow temperature. |
| `flow_temperature_entity` | (empty) | Only if the flow temperature is a separate sensor rather than the heating entity's current temperature. |
| `heat_meter_heating_entity` | (empty) | A heat meter's lifetime kWh of heat given out while space heating (net of defrosts), such as a Home Assistant integral of the measured heat output. Set with `heat_meter_hot_water_entity`. See **Measured with a heat meter** below. |
| `heat_meter_hot_water_entity` | (empty) | The same meter's lifetime kWh of heat given out while heating the hot water. |
| `ev_on_smart_load` | true | On if the EV charger is wired through smart load port 1. Its use is then taken off the smart load figure. Turn off if the charger is on its own circuit. |
| `edit_access` | admins | Who can save or delete anything (rates, bills, income, notes, settings, restores, imports): `admins` (Home Assistant administrators and the owner), `owner` (only the owner) or `everyone`. Everyone else signed into Home Assistant can still open the app and look. |
| `edit_users` | (empty) | Home Assistant users (username or display name) who can always make changes, whatever `edit_access` says. |

### Who can see it and who can change things

The app's sidebar entry shows for every Home Assistant user. Anyone who isn't allowed to make changes (see `edit_access` and `edit_users`) gets a view-only app: the forms and the Edit and Remove links are hidden, and the app refuses any change they try to send. Folding sections stays in their own browser. Home Assistant tells the app who opened it; when the app can't read Home Assistant's list of users, it lets changes through rather than locking everyone out, and says so in its log.

## Optional equipment

The EV charger and smart load tiles appear only if their sensors exist in Home Assistant.
With neither, the figures by device and the chart of what was using it are left out.

- **Smart load**: `sensor.sigen_plant_smart_load_1_power` and
  `sensor.sigen_plant_smart_load_1_total_consumption`.
- **EV charger**: `sensor.tesla_wall_connector_total_power` and
  `sensor.tesla_wall_connector_energy` (Tesla Wall Connector integration). For another
  charger, change these two entities as described below.

## Using different sensors

1. Copy [`config/metrics.toml`](https://github.com/Suchabadpanda/ha-energy-tracker/blob/main/energy_tracker/config/metrics.toml)
   into this app's config folder (the `addon_configs` share, in the folder ending
   `_energy_tracker`), keeping the name `metrics.toml`.
2. Change the `entity` values to your sensors. Keep the `name` values as they are.
3. Restart the app.

Power sensors may be in W or kW and energy sensors in Wh, kWh or MWh; they are converted.
Grid power must be positive when importing, and battery power positive when charging.

## Live tiles

**Right now** and the Overview's live figures follow Home Assistant directly: when a power sensor
or the battery level changes, the tile shows it within a couple of seconds. The status at
the top of the page reads **Live** while this is working. How quickly a figure moves is
then set by how often the Sigenergy integration itself updates its sensors.

These live values are only shown, not stored. Everything else on the page (charts, energy
totals, costs) still comes from the readings stored every `poll_seconds`. If the live
connection drops, for example while Home Assistant restarts, the tiles carry on from the
stored readings and reconnect on their own.

The **Battery charge** tile also shows how many kWh are left in the battery and a bar of how
full it is. The kWh come from the battery's usable size: the size entered under **Battery
used for the plan** in the Tariff switch planner, or else the size worked out from the last
90 days of charging.

## Costs

- Costs come from the inverter's lifetime import and export counters, split into half-hour
  slots and priced with the rates that applied on each day. Expect small differences from
  your bill.
- Enter prices before VAT and set the VAT percentage, or enter prices including VAT and
  set VAT to 0. VAT is added to import and the standing charge, not to export.
- "Saved by off-peak" is what the same import would have cost at the dearest rate, minus
  what it did cost. On half-hourly prices it is measured against each day's average price.
- **Extra income** and **Net cost after income** lines appear under Cost today and the month's
  cost on days with extra income (Axle events and the like, from Money → Extra income).
  Net cost itself stays the electricity alone: import, standing charge and the supplier's
  export credit. An Axle event is counted once it has been measured, a few minutes after it
  ends; until then the tile says it is still to be measured. A recorded event's amount is an
  estimate (kWh exported in the event times the Axle rate) until you enter the real payment.
- The **History** section shows the same two tiles for the day, week, month or year being
  viewed. Axle events are shaded on its chart, and hovering a shaded bar gives the event's
  times, the kWh exported and its payment.
- **Cost by device**, under Cost today and the month's cost, gives what the house load
  (everything except the heat pump and EV charger), the EV charger and the heat pump (or
  other smart load) cost, in that order. It is shown when a smart
  load or an EV charger is fitted, and worked out the same way as **Running costs by
  device** below, following the energy through the battery. A line underneath says how much
  of the period's import is still in the battery, or how much was bought before it. The
  standing charge and export credit are left out, as they belong to the house as a whole.
- Under the heat pump, its cost is also split into **Heating** and
  **Hot water**. Name the hot water cylinder's temperature sensor in the
  `hot_water_tank_entity` option and it is **measured**: whenever the tank temperature rises
  by a degree or more in half an hour, the cylinder is being reheated, and the heat pump's
  electricity in that half hour counts as hot water. Better still, name the heat pump's hot
  water mode in `hot_water_mode_entity`: the split then follows exactly when it was heating
  the cylinder (see Estimated SCOP). Without either, or on days its
  readings do not cover, it is estimated: up to the heat pump's usual use on warm days
  counts as hot water. The note under it says which. Energy today shows the same split in kWh.
- With the heat pump's modes set up (see Estimated SCOP), its note also gives the estimated
  **COP today** (so far) under Cost today, and its **SCOP** for the month under the month's
  cost, with the heating and hot water figures apart.

### Time windows

Under **Tariff rates**, give a **standard rate**, then **Add a time window** for each
period of the day with a different price: one for a single cheap period, or up to six for
tariffs with several. A window may run past midnight (23:30 until 05:30). With no windows,
the standard rate applies all day.

### Following Octopus's published prices

For an Octopus tariff whose price changes every half hour (Agile) or from time to time (a
variable tariff such as Flexible Octopus), choose your region and the tariff under
**Published prices to follow**. Each half hour is then charged at the price Octopus Energy
published for it, so past price changes are included.

- Published prices already include VAT, so VAT is not added to them. The standing charge
  is still what you type in.
- Prices are fetched within a minute of saving, back to when your readings began, and
  topped up every hour (tomorrow's are published in the afternoon). The **Tariff rates**
  table shows the dates they are held for, and says if a fetch failed.
- The rates you type in are still needed: they are used for any half hour with no
  published price, such as dates before the tariff existed.
- Only a tariff code and a region letter are sent to Octopus Energy.
- Performance treats the cheapest four hours of each day as that day's cheap rate.

### Following a Home Assistant price sensor

Some tariffs add cheap times at short notice, such as E.ON Next Drive Smart's extra
charging slots, when the whole house is charged the cheap rate. To price these, point the
app at a Home Assistant sensor that gives the import price right now, in pounds per kWh:

- `import_rate_entity`: the price sensor. Every half hour is priced at what it showed a
  quarter of an hour in, recorded from Home Assistant's history every 15 minutes (back to
  when readings began, up to 29 days).
- `smart_slot_schedule_entity` and `smart_slot_rate_entity` (optional): a sensor whose
  `schedule` attribute lists the planned slots (`[{start, end}]`) and the slot rate. Half
  hours in a planned slot are priced ahead, then replaced by what really happened.

The rates you type in are still used for anything with no recorded price, and for the
day and cheap rates that savings and Performance compare against. A tariff following
Octopus's published prices ignores the sensor.

## Costs by year

On the History page: every year's import, import cost, export credit, standing charge, net
cost and what off-peak charging saved, with **Net cost month by month** underneath (choose a
month to open its costs, further up the page).

With extra income entered (Axle payments and the like), two more columns appear: **Extra
income**, shown as a minus as it comes off, and **Net cost after income**: the net cost less that
income. Income is counted over the same days as the electricity, so a year counted from
November only includes November's income onwards.

Above the month-by-month grid, tick **Take off extra income** to show the net cost after
income in the grid instead of the electricity's net cost. The choice is remembered on that
device.

## Running costs by device

Shown when a smart load or an EV charger is fitted. For today, and for each month and year,
it gives the energy each device used and what it cost. Click a year to show or hide its
months.

The energy is followed to where it came from. In every half hour the house is supplied by
solar, the grid and the battery, and each device pays its share of that half hour's
supply:

- **Grid power** at that half hour's price, with VAT.
- **Battery power** at what putting the energy into the battery cost. The app keeps a
  running account of the battery: grid charging adds its cost, solar charging adds
  nothing, and losses charging and discharging it are allowed for.
- **Solar** used straight away costs nothing.

So a car charged overnight costs the night rate, and the house run from the battery during
the day carries the cost of charging it overnight. Within each half hour, devices share by
how much each used.

- **Battery export**: electricity stored in the battery and later sold back to the grid,
  during an export event say, is no device's. What it cost to store is shown on its own,
  as Battery export; the payment for it is in Export credit.
- The devices and battery export add up to the import cost, give or take energy still in
  the battery at the end of the period, or bought before it and used from the battery.
- Export: solar is exported before anything is stored, and the battery is charged from
  solar before the grid.
- The standing charge and export income are left out. They belong to the house as a whole.
- Without battery charge and discharge readings, each day's import cost is shared out by
  how much of that day's electricity each device used instead.
- If the heat pump has its own energy meter in Home Assistant, name it in the
  `heat_pump_energy_entity` option. The heat pump's use is then taken from that meter, the
  EV charger from its own counter, and the house load is what is left. The smart load
  circuit is not needed. After setting it, restart the app and run **Import older
  history** to bring in the meter's past readings.
- Device figures start from the first whole day every device counter was being read. If
  the smart load sensor was switched on later than the others, earlier days would
  otherwise show the heat pump as using nothing and count its use as the house's. History
  from before then can only come from Home Assistant's long-term statistics (see **Older
  history**).

## Plugs and appliances

On the Devices page: what each smart plug and appliance used and cost today, this week (from
Monday), this month, this year, last year and in its lifetime. **Month by month** has every month since each
was first recorded, in kWh or cost.

**Choosing them.** With the Panda Dashboard (0.3.187 or later), its devices are added here when an
administrator opens its Devices page, and changes made there are followed. What you change or
remove here stays as you left it. A device taken off the dashboard stays here, with its history,
until you remove it. Without the dashboard, open **Choose plugs and
appliances** and pick each one's energy sensor: a counter in kWh that Home Assistant keeps
statistics of. Counters that go back to zero each day or month are fine.

- **Lifetime total**: tick it for a counter that has never gone back to zero. Use from before
  Home Assistant knew it is then counted too. It has no dates, so it has no cost.
- **First used**: with the month (2018-10) or day, the cost of that earlier use is estimated and
  shown with ≈. It is spread evenly and priced as if all from the grid at the day rate. Before the
  rates entered here begin, the UK average for the year is used (DESNZ Quarterly Energy Prices,
  table 2.2.4).

**How cost is worked out.** By the hour, from where the house's power came: the grid at that
hour's price, the battery at the cheap rate, solar free. **Running costs by device** also counts
the energy lost in charging the battery, so the two differ a little. Plugs and appliances are
part of its House load, not extra to it. Hours from before the house's own readings are priced as
if all from the grid.

An hour above 3.5 kWh is taken as a fault in the counter and left out. The hour under way is up to
date to the last five minutes or so.

## Averages

Every figure here is an average per day, so a 28-day month, a 31-day month or a month only
partly recorded (marked *) can be compared fairly. Choose **By month** or **By year**.

- **Tiles**: the last 30 days, against the 30 days before and, once there is a year of
  readings, the same 30 days last year. Energy changes are shown as a percentage, the net
  cost as an amount per day.
- **Table**: used, house load, EV charger, heat pump, solar, imported and exported, all in
  kWh a day; **self-sufficient**, the share of the electricity used that your solar
  covered (see Performance); **net cost** a day (import less export credit, with the standing charge); and the
  average outdoor temperature where it was recorded.
- Below the tiles: weekdays against weekends over the last 90 days, and the busiest and
  quietest days of the last year.

Device figures start from when every device meter was being read, so earlier months show –.

## Heat pump and the weather

Shown when a smart load is fitted. Each dot on the chart is a day: the heat pump's use
against that day's average outdoor temperature. The line is the trend on days cold enough
to need heating.

- **Extra use per °C colder**: how much more the heat pump uses on a day one degree colder.
- **Use on warm days**: its use on days above 15.5 °C, which is mostly hot water.
- **kWh per degree day**: each day adds "degree days" for how far its average fell below
  15.5 °C, the usual UK base for heating. Dividing the heat pump's use by them gives a
  figure that can be compared from one winter, or month, to the next whatever the weather.
  If it rises, the heat pump or its settings are working less efficiently. Winters run
  October to April, and months with little heating are left blank, as hot water would
  swamp the figure.

### Estimated SCOP

There are two ways of estimating it. The first needs no survey and is the better one.

**From the heat pump's modes.** Name the entities that show what the heat pump is doing
(`hot_water_mode_entity`, `heating_mode_entity`) and the cylinder's temperature
(`hot_water_tank_entity`) in the add-on's options, and enter the cylinder's size in litres
under **Your heat pump's details**. Then:

- Each half hour's electricity goes to hot water for the share of it the hot water mode was
  on; the rest to heating if heating was switched on, otherwise to standby. A heat pump does
  one job at a time, so this split is exact, give or take the moment it switches.
- If the heat pump's readings freeze as a reheat ends (the hot water mode then reads "on"
  until they come back), the reheat is taken to end where the tank and the flow last
  changed, once neither has changed for 10 minutes; the electricity after it is heating.
- **Hot water heat** is measured at each reheat: the cylinder's temperature rise × its
  litres × 0.001163 kWh. A cylinder's sensor sits part-way up, though, and the tank sits in
  layers: after showers, cold water has risen past the sensor while the top is still hot, so
  taking the whole tank as rising from the sensor's reading overstates the heat (a COP of
  5.3 where 3.5 to 4 is real). Enter under **Your heat pump's details**:
  - **Tank sensor height**, as a share of the cylinder's height from the bottom (a sensor
    pocket level with the top of the coil is about 40%). The tank is then taken in two parts:
    below the sensor, running down to the mains temperature at the bottom; above it, running
    up to the last reheat's peak at the top. How far the sensor has fallen towards the mains
    temperature says how much cold water came in, so a reheat after standing losses alone
    still counts close to the whole tank's rise.
  - **Heat pump most output** (kW): no reheat is credited with more heat than this for as
    long as it ran. A 62-minute reheat on a 5 kW heat pump cannot have made 8 kWh.
  - **Mains water temperature**, if known; otherwise a typical UK figure for the time of
    year (about 8 °C in February, 17 °C in August).
  Without them the whole tank counts, as before. The weekly legionella cycle (above 57 °C,
  partly on the immersion heater) is counted in, as it is a real cost.
- **Heating heat** has to be modelled, without a heat meter: a heat pump's efficiency
  follows the lift from the outdoor air to the flow water, as a share of the ideal (Carnot)
  efficiency. Enter the **design SCOP** and the **design flow temperature** it is for (both
  on an MCS certificate) and the share is worked back from them, the way SCOP is rated: over
  the SCOP standard's average climate, with the flow following a straight weather
  compensation curve from the design flow at the design outdoor temperature. Or enter the
  **heating efficiency share** yourself (from a heat meter, say), which takes precedence.
  Without either, a typical 45% is used. The hot water reheats are not used for this: a
  cylinder sensor low in the tank overstates their heat, and the flow reading often freezes
  during a reheat.
- The **hot water COP** used for days without a measured reheat is the pooled figure of the
  latest 10 reheats, so a change to the heat pump (a longer booster heater delay, say) shows
  within days.
- Days before the modes were collected (Home Assistant keeps them for about ten days, so
  that is how far back they are brought in) are split from the heat pump's total use, and
  take their flow temperature from your weather compensation curve, as fitted from the
  measured days. This gives a figure for the whole year, as far back as the heat pump's
  readings go.

The **Estimated SCOP** box shows yesterday's COP, this month's and this year's SCOP (all the heat ÷ all the
electricity, including standby), the hot water COP, and a table by year and month with the
heating and hot water figures apart. If a measured figure is far outside what a heat pump
can do (a wrong cylinder size, say), the typical figure is used and the hint says so.

Under the tiles, the Daily, Weekly, Monthly and Yearly buttons switch a chart of the SCOP
over time: overall (all the heat ÷ all the electricity, standby included), heating and hot
water. Hover a period for its figures. The design SCOP, if entered, is a dashed line.

The **Predicted SCOP** tile, also a dashed line on the chart, is where this year is heading:
the predicted heat for the year (see Heat generated) over the predicted electricity, which is
fitted to the weather the same way. Days still to come are predicted from their usual
temperatures, so the winter ahead, when the heat pump works harder, is allowed for.

### Measured with a heat meter

With `heat_meter_heating_entity` and `heat_meter_hot_water_entity` set, each whole day the
meter covers (no gap of more than 20 minutes in its readings) uses the heat it measured,
for heating and for hot water, instead of the model. Its electricity is still split by the
heat pump's modes, so set `hot_water_mode_entity` to the same signal the meter splits on.
Today so far is measured too.

The metered days also calibrate the model for the days before the meter: once they hold
10 kWh or more of heating electricity, the share of the ideal efficiency (eta) is the
meter's heat over the ideal heat at those days' flow and outdoor temperatures, and with
3 kWh or more of hot water electricity, the hot water COP is the meter's. These replace the
design, entered or typical figures, so the months before the meter are estimated from how
this heat pump really performs, and a year's SCOP adds the measured and estimated days
together (all the heat over all the electricity). The tables show how many days were
metered. Meters reset or replaced (a fall of more than 0.5 kWh in a day) leave that day out;
smaller falls are defrosts taking heat back, and count against the day.

### Heat generated

Below it, **Heat generated** shows the heat the heat pump put out: yesterday, the last 7
days, this month and this year so far, and a **prediction for the whole year**. The Daily,
Weekly, Monthly and Yearly buttons switch the chart (hot water and heating stacked) and the
table (folded under "Show as a table"), which also gives the electricity used and the COP.
Weeks start on Monday. The heat
is the same estimate as the SCOP above, so it is only there once the heat pump's modes are
set up, and today is left out until it is over.

The prediction fits each day's heat over the last year to how cold the day was: a daily
amount for hot water (and mild days), plus so much for every degree day below 15.5 °C (or
the base set under Your heat pump's details). Days of the year with a figure count as they
are. Every other day is predicted from its outdoor temperature if one was read, the same
date in an earlier year if not, and otherwise a typical southern England temperature for
the month. The range allows for how well the fit matches, not for an unusually cold
winter. It needs 14 days of figures, including some needing heating, so in a first summer
there is no prediction until the weather turns.

**From the heat loss survey.** Under **Your heat pump's details**, enter the figures from the heat loss survey done for the heat
pump (an MCS heat loss report, say): the total heat loss in kW, and the outdoor and indoor
temperatures it was worked out for. Optionally add the survey's heating degree days a year
and its design SCOP, to compare against.

The tracker then works out how many kW the home loses for each degree colder outside (heat
loss ÷ the difference between the two temperatures), estimates the heat needed each day
from how far that day's average fell below 15.5 °C, and divides it by the electricity the
heat pump used for heating that day (its use less the usual warm-day hot-water use). Added
up over a month or a winter, that is an **estimated SCOP**, shown in a tile and a table
column headed **Survey SCOP**. Months with little heating are left blank.

Treat it as a guide. Heat loss surveys tend to overstate the heat loss, which makes the
SCOP look better than it is, and keeping the home cooler than the survey assumed makes it
look worse. It is most useful for comparing one month or winter with another. Only a heat
meter measures it exactly.

The outdoor temperature comes from Home Assistant's weather entity (a forecast service,
which reports the temperature near you), or from your own outdoor sensor if you name it in
the `outdoor_temperature_entity` option. A sensor outside, out of the sun, is more accurate.
When the app starts it brings in the temperatures Home Assistant already has, once: years
of hourly averages for a sensor with long-term statistics, or about ten days for a weather
entity. A day counts once it has at least 12 hours of readings.

## Room comfort and balance

**Room comfort and balance**, on the Devices page, shows how warm each room is against the
temperature you aim for, and how evenly the heating reaches them.

Under **Rooms and target**, add a row for each room: its name, its temperature sensor and,
if it has one, its humidity sensor. Start typing to pick from the sensors Home Assistant
has. Set the **target**, the **comfort band** either side of it (1 °C by default) and the
**comfort hours** (07:00 to 22:00 by default). No restart is needed: the rooms are read from
the next poll, and whatever history Home Assistant already has for those sensors is brought
in once (years of hourly averages for sensors with long-term statistics), so the monthly
and yearly figures fill in straight away.

- **The tiles** cover the last 7 days: the house average (the average of the rooms), the
  share of room-hours in the comfort band, the **spread** between rooms, and the coldest
  room with how far it runs below the house average.
- **The last 7 days, room by room**: each room now, its average, lowest and highest, how it
  compares with the house average, and the share of hours in the band, too cold and too
  warm. With a humidity sensor, its average humidity and the share of hours above 60%, when
  damp and mould become more likely.
- **Averages**: **Daily**, **Weekly**, **Monthly** and **Yearly** buttons switch a chart and
  a table of each room's average temperature, the house average, the spread, the share of
  hours in the band and the average outdoor temperature. The chart shades the comfort band
  with the target through it. Hover a period on the chart, or a room's figure in the table,
  for more. Daily covers the last 90 days. The table is folded under the chart: open
  **Show as a table** to see it. Both choices are remembered on this device.

The figures are worked out from hourly averages. **Comfort hours** leaves out the night,
when the heating is usually set back on purpose; choose **All day** to count every hour.

**Bedrooms at night.** Tick **Bedroom** beside each bedroom under **Rooms and target**, and
set the **night target** (19 °C by default: advice for sleeping is usually 16 to 19 °C) and
its band. Night is the hours outside the comfort hours (22:00 to 07:00 by default). Choose
**Bedrooms at night** above the section to see the bedrooms only, at night, against the
night target: the same tiles, room table, chart and averages, with each night belonging to
the day it starts on and counted once it is over. A bedroom that warms up overnight (the
heat pump pre-heating the house on a cheap night rate, say) shows as **Too warm**. In the
comfort hours view, a **Bedrooms too warm at night** tile gives the last 7 nights at a
glance.
The spread is how far apart the warmest and coldest rooms were in the same hour, averaged:
the balance between rooms, whatever the overall level. A spread above about 2 °C says the
rooms are far apart: balancing the radiators, or smart radiator valves, would even them
out before the heating is turned up. Today is counted once it is over.

## Drift watch

Looks for slow changes that nothing else would point out: the last 7 whole days against the 28
before them. Each figure is fitted against how cold its day was, so a cold week does not count
as a fault.

A check trips only when the change is both large enough to matter and more than chance would
give (at the 99% level, as there are a dozen checks looked at every day):

| Check | Trips at |
|---|---|
| Heating electricity | 15% and 1 kWh a day more |
| Heating COP | 10% and 0.2 lower |
| Hot water COP | 12% and 0.25 lower |
| Hot water electricity | 25% and 0.5 kWh a day more |
| Always-on load (the lowest tenth of midnight to 06:00, without the heat pump and car) | 25% and 40 W more |
| Water pressure (each day's highest hour, needs `water_pressure_entity`) | 5% and 0.12 bar lower |
| Each room's temperature | 0.7 °C colder |
| Battery efficiency (allowing for how full it was at each end) | 4 points lower |

It cannot tell a fault from something you did on purpose, so your notes from those weeks are
shown with it. A figure needs 10 of the 28 days and 5 of the 7. The first figures of each day
come after midnight.

## Rooms that lose heat

At night, whenever the radiators get no heat for 45 minutes or more (the heat pump is heating
the hot water, or resting), every room starts to cool. How fast, for how much colder it is
outside, is how leaky the room is. The rooms and their sensors are those under **Rooms and
target**, and it needs the smart load circuit's power readings.

- **Cools by** is the speed with the room 20 °C warmer than outside, over the last 60 nights.
  The first 15 minutes of each pause are left out, while the radiators are still warm. A room is
  ranked after 8 hours of pauses.
- **When 10 °C colder outside** is how far the room falls behind the rest of the house in the
  cold. A leaky room does, and so does one whose radiator is too small.
- Air conditioning heating a room at night hides its leaks, and different makes of sensor report
  at different speeds. Trust the order more than the exact figures.

## Supply headroom

**Supply headroom**, on the Devices page, shows how close the house comes to what its supply
can carry, and what was running when it came closest. It uses the power readings kept in
full detail (the last `detail_days`, 30 by default), averaged over each minute.

Enter your **main fuse** in amps under **Your supply** (it is printed on the service fuse
by the meter: 60, 80 or 100 A for most homes). At 230 V that sets what the supply can carry:
100 A is 23 kW. The tiles then show the highest import, the headroom left at that moment,
and the minutes spent above 90% of the supply. **Busiest half hour** is the most imported
in any half hour over the last 12 months, as an average, from the import meter.

- **The highest moments** lists up to eight peaks, at least half an hour apart, split into
  the heat pump (or other smart load), the EV charger, the battery charging from the grid
  and the rest of the house. Solar and battery output were reducing import at the time, so
  the parts can add up to more than the import.
- **Through the day** shows each hour's highest import and a typical day's highest, against
  the supply's limit: where the heat pump, the car and the overnight battery charge overlap.
- **Exporting**: enter the **export limit** agreed with your network operator (3.68 kW for
  most single-phase systems connected without an application) to see how often exports
  were held at it. While they were, solar beyond what the house and battery could take was
  held back. How much can't be measured, but the minutes and days are the case for a higher
  limit.

A main fuse can carry a little more than its rating for a while, so treat this as a guide
to how much room there is, not a safety check: ask an electrician or your network operator
before adding a large load.

## Overnight charge

**Overnight charge**, on the Devices page, asks whether the battery was charged about right
in the cheap window. Each day runs from the end of the cheap window to the start of the
next, and for each the app finds:

- **Charged to**: how full the battery was when the cheap window ended.
- **Lowest**: the lowest it fell before the next cheap window, and when.
- **Bought dear**: electricity bought at a dearer rate *after* the battery reached its
  reserve, for want of charge. Dear-rate import while the battery still had charge (the
  house wanting more power than the battery can give) is not counted.
- **Would have done**: the charge level that would have just lasted: what it started at,
  less what was never used, plus what was bought dear for want of charge. Over 100% means
  even a full battery would not have lasted.

A day **ran short** when more than 0.5 kWh was bought dear after the battery emptied, and
had charge **to spare** when it never came within 2 kWh (or a tenth of the battery) of its
reserve. The **Would have done** tile is the level that would have been enough on four days
in five, rounded up to the next 5%: a starting point for the inverter's charge target.
Solar refills the battery in the day, so the figure falls in sunny months; look at the last
30 days for what suits now, and **Month by month** (90 days or 12 months) for how it changes
through the year.

The battery's size is the one used by the tariff switch planner (entered there, or worked
out from charging). The reserve, the level the battery is kept above, is worked out as about
the lowest level seen in the last 90 days; enter it under **Battery reserve** if that is
wrong. It needs a tariff with fixed cheap times: on half-hourly prices the cheap time moves
from day to day.

## History and downloads

**History** shows any past day, week, month or year: solar generated, energy used, imported
and exported, as totals and as a bar chart split into hours, days or months. Use the arrows
to step back and forward, and **Latest** to return to the current period. Point at a column
(or tab to it) to see its figures, or open **Show as a table**.

It is worked out from the energy counters, so it covers the whole of the stored history,
including anything brought in by **Import older history**.

**Cost by device**, under the totals, gives a card for each device over the period: the house
load, the EV charger, the heat pump (or other smart load) and, if any was sold, battery export.
Each card shows the cost, the kWh, its share of the total and the average price per kWh. The
figures are the same days as **Running costs by device** on the Devices page, added up, so the
two pages agree. They start when the device readings begin, and the standing charge and export
income are left out. The cards are only shown where a smart load or an EV charger is fitted.

**Download CSV** saves the period being viewed as a spreadsheet file, with one row per half
hour, hour, day or month. Columns are energy in kWh for every counter collected, plus import
cost and export credit in your currency at the rates in force at the time. The standing charge is
not included in the rows. Times are local, and an empty cell means there was no reading.
Half-hourly rows are only as detailed as the stored readings: imported history is hourly, so
its half hours are an even split.

If the download does not start inside the Home Assistant phone app, open Home Assistant in
a web browser instead.

## Performance

**Performance** measures how the system is doing over the last 30 days, 90 days, 12 months
or everything stored, in whole days up to yesterday.

- **Self-sufficiency**: the share of what you used that your solar covered: use, less what
  was imported, plus what was exported, as a share of use. Solar you sold counts as yours, so
  cheap electricity stored in the battery and sold back does not push the figure down. What
  the battery loses in storing does. It stays between 0% and 100%.
- **Battery efficiency**: energy out for every 100 in. Shown once there are two weeks of
  battery readings, because over a short time the battery may just be fuller or emptier
  than it started.
- **Dear-rate import**: everything bought outside your cheapest rate, with its cost.

**Month by month** gives the same figures for each month.

### Would more panels, or a bigger inverter, pay?

Below the battery estimate, a table shows what 1 to 4 kWp more panels would add each year:
the extra generation, how much would be lost to the inverter's limit, and the saving.
Enter your system under **Your solar system**: the panels' size, the inverter's limit for
solar, optionally a bigger inverter to compare, and optionally a price per kWp to see how
long each option takes to pay back.

The household is run again on your own tariff with the panels' output scaled up, half
hour by half hour, and the battery working as in the tariff switch planner. Extra solar
covers the house first, then fills the battery, then is exported. Panels facing a
different way would produce at different times of day, so treat the figures as a guide.
The panel size is estimated from the readings until you enter it, and tends to come out
a little low.

### Would a bigger battery pay?

On a tariff with a cheap rate, this replays the days measured and asks what would have
happened with more capacity. Energy bought at a dearer rate on a day is what the battery
failed to cover. Extra capacity, charged at the cheap rate, would have avoided up to its
own size of that, once a day. The saving is the dearer price avoided, less the cheap price
of charging, allowing for the battery's measured efficiency (90% until that is known).

It is an upper limit. It assumes the inverter can supply the extra power when it is wanted,
that the cheap window is long enough to fill the extra capacity, and that your usage stays
the same. With under a year of readings the yearly figures are scaled up and marked rough.
To judge a purchase, divide the price of the extra battery by the yearly saving.

## Before and after an upgrade

**Before and after an upgrade**, on the History page, sets the weeks before a change to the
system (more panels, a new inverter) against the weeks after it. Enter the day it was done
under **The upgrade**, with what changed and, optionally, the panels' size before and after
for the change to expect. Choose 30, 60 or 90 days each side. The upgrade day itself is left
out, and only whole days up to yesterday count. Until the day comes, the section says how
many days from before it are ready to compare with.

Solar depends on the season far more than on anything changed: the month after an upgrade
in November has much less daylight than the month before it. So each day is set against
how much sun a cloudless sky gives on that date at your latitude (from Home Assistant's
home zone, or southern England if that is not set), and the "before" solar is scaled to the
"after" period's daylight:

- **Solar, allowing for the season**: the change in solar once the daylight is allowed for,
  beside the change expected from the panels' sizes.
- **On clear days**: the same for the sunniest fifth of days, against what a cloudless sky
  gives. Cloud is not allowed for otherwise, and this is the steadier check.
- **Self-sufficiency** and **Net cost a day**: the change in each.

The table has each figure per day before and after: solar, used, imported, exported,
dear-rate import, self-sufficiency, net cost and the average outdoor temperature. Use, import and cost move with the weather too (more heating in colder weeks),
so compare the temperatures before reading much into them. Under two weeks after the
upgrade, a few unusually sunny or cloudy days can still swing the figures.

## Monthly summary

**Monthly summary** puts a calendar month on one page: what it cost and why, how that
compares with the month before and the same month last year, what the panels made, how
much was bought outside the cheapest rate, any extra income, and the dearest, cheapest,
sunniest and busiest days. It opens on last month; use the arrows for others.

**Print** prints the summary on its own, or saves it as a PDF if you choose that as the
printer. It counts whole days up to yesterday, so the current month is a part month and is
marked as such, as is any month the readings only partly cover.

## Yearly report

A calendar year on one page: what electricity cost, what the panels made, how much of what
you used came from them, what the smart load and the EV charger used, extra income, how
much of the system's cost had been saved by the end of the year, and the year's standout
days. Below that, the year beside the one before, and a line for each month.

Use the arrows to move between years and **Print** to print the report on its own. **Hide
costs** leaves out every figure about money, so the report can be shared or printed for
someone else; press it again to bring them back. The
current year is shown "so far". A change between two years is only worked out when both
are complete, since part of a year against a whole one is not a fair comparison.

## Notes

Under **Notes**, pin a note to a day: a tariff change, a service visit, a new appliance,
time away. Notes show as a small yellow marker on the history chart (in the column for that
day, week or month) and on the return on investment chart; point at a marker to read it.
They are included in **Download settings**.

## Bill check

**Bill check** compares a bill or statement with what the tracker measured over the same
dates. Open **Add a bill** and enter the first and last day billed, and whichever figures
you have: energy imported, the amount charged (energy and standing charge together, with
VAT, before any export payment), energy exported and the export payment.

### Reading a bill PDF

Instead of typing, choose the bill's PDF under **Add a bill** and press **Read bill**. The
form is filled in with the billing dates, units and amounts found, and a note lists the
rates, standing charge and VAT quoted on the bill. Nothing is saved until you press **Save
bill**, so check the figures against the bill first.

### Correcting your rates from a bill

The rates on each bill read are compared with the rates the tracker holds for the bill's
first day. Where they differ, a box lists each difference (cheap rate, day rate, standing
charge, VAT, or export rate) with two buttons:

- **Correct the rates in use**: replaces the wrong figures in the set of rates that covers
  the bill. Use this when the rates were typed in wrongly.
- **Start new rates on** the bill's first day: adds a new set of rates from that date and
  leaves earlier days alone. Use this when the price really changed.

Nothing changes until you press one, and every cost on the page is then worked out again.
Rates are only matched up when the bill and the tracker show the same number of import
rates; otherwise the box says so and the rates are left for you to edit. A bill says
nothing about time windows, so those are never changed.

- The PDF is read on your own device. It is not stored and not sent anywhere.
- It works on PDFs downloaded from the supplier, which contain real text. A scan or a
  photo of a paper bill cannot be read.
- It is built around the bill layout that E.ON Next and Octopus Energy share. Bills from
  other suppliers may give some figures or none; type in whatever is missing.
- Choose several PDFs at once to read them into a list. Each is shown with what was found;
  any that could not be read, or that match a bill already saved, are skipped. **Save**
  then stores the rest together.
- Import and export statements are read separately; add each as its own entry.
- On a dual-fuel bill only the electricity is read.

Bills are grouped under the year most of their days fall in, with a line for each year
giving its count and totals; click a year to fold its bills away. Within a year they are in
date order by the first day billed; click **Bill period** to switch between oldest first
and newest first. Underneath, **Total** adds up the bills, the
tracker's figures for the same bills, and the difference, and a line at the top says the
same in words. Totals compare like with like: each column adds up only the bills that have
that figure, and a bill is left out if the tracker's readings do not cover all of its dates.

Each bill is shown above the tracker's own figures and the difference between them. The
inverter and the supplier's meter are separate instruments, so a percent or two is normal.
A larger gap in kWh points at the metering; a gap in money with matching kWh points at the
rates entered under **Tariff rates**, or at an estimated reading on the bill.

## Other currencies

Set `currency_symbol` and `currency_minor` on the Configuration tab to show amounts in
another currency. Prices are always entered in the small unit per kWh, with one hundred to
the main unit. The Octopus Energy price lookup is for Great Britain only.

## Return on investment

**Return on investment** (called Payback before 0.18) shows how much the system has saved, how much of its cost that covers, and an
estimated break-even date, with a chart of savings building up towards the cost.

Open **System cost and settings** and enter the install date and what you paid. Later
additions (more panels, a second battery) can be added as further lines with their dates.

How it is worked out:

- **Saving each day** = what your household's whole consumption would have cost bought from
  the grid, with no export income, less what you actually paid.
- **"Without the system I would be on"** sets the prices used for that. The default is your
  own tariff, so anything you would run at the cheap rate anyway, such as charging a car
  overnight, still counts as cheap. To measure against another tariff, add it under
  **Compare tariffs** and choose it here.
- **Break-even estimate**: with a full year of readings, the last 12 months are repeated
  into the future, so the seasons are respected. With less than a year the average is
  carried forward and the estimate is marked **rough**; it firms up as readings build.
- Time between the install date and the first reading is filled in at the average, and the
  amount is stated under the chart.
- **Also compare with**: under **System cost and settings**, choose a second tariff from
  your comparison list to draw a purple line of savings measured against it instead, with
  its own projection and a tile giving the break-even date. Typically this is the standard
  variable rate: "what has the system saved against doing nothing at all", beside "what
  has it saved me as I actually live". So that past price changes count, set that tariff to
  follow Octopus's published prices (see Comparing tariffs); otherwise its typed-in prices
  are used for every day.
- **Saved, from your bills**: a second line on the chart, and a tile, working out the
  savings from the bills entered under **Bill check** instead of the tracker's own
  costing. On each day a bill covers, what you paid is the bill's charge spread evenly over
  its days, less the payment on an export bill for that day (or, without one, the export
  credit the tracker measured). Days no bill covers use the tracker's figure, and the line
  stops at the last billed day. The note under the chart gives both totals to that day.
  A dashed blue line carries on from the last bill at the rate the bills show, worked out
  the same way as the main projection, with its own break-even date in a tile.
- **Progress bar**: how much of the cost has been paid back, the amount remaining and when
  it is expected to be recovered. Once the system has paid for itself it shows the profit
  so far.
- **Projected profit**: the chart runs on past break-even to a number of years after the
  install date (20 unless you change **Look ahead** under **System cost and settings**).
  Everything above the system cost line is shaded as profit, and a tile gives the figure
  at the end. This assumes the system keeps working at no further cost. A battery or an
  inverter may need replacing within that time, and that is not allowed for, so treat the
  later years as a ceiling, not a forecast.
- **Extra income** always counts towards what has been saved. Only **regular** income
  (such as Axle's monthly payments) is carried forward in the projection, at what the last
  year paid; **one-off** income (a referral bonus, say) never is. Regular income is carried
  forward as it is: it does not age with the equipment or follow energy prices.
  - **Regular income of at least (£ a month)**: Axle pays a minimum each month, so set it
    here (10, say) and the projection never assumes less, even before a year of payments
    has been recorded.
  - Untick **Assume regular income carries on** to leave all extra income out of the
    yearly figure and the projection, if the payments may stop.

### Optional yearly assumptions

The main estimate assumes today's prices and performance continue. Fill in any of these to
see a second break-even date, and a second line on the chart, that allows for them:

| Setting | Typical | What it does |
|---|---|---|
| Panels lose each year | 0.5% | Shrinks the solar part of the savings. Panel warranties usually promise 85 to 90% of output after 25 years. |
| Battery loses each year | 2% | Shrinks the battery part of the savings. Battery warranties are often 70% of capacity after 10 years; check yours. |
| Electricity prices change each year | none | Scales all savings up or down. There is no reliable forecast, so enter your own view. A rise brings break-even forward, so it is the assumption most likely to flatter the result. |

To apply the ageing rates to the right part, savings are split in two. The solar part is
what the panels alone would have saved with no battery: generation used directly in each
half hour, at the import price for that time, plus the rest exported. The battery part is
everything the system saved beyond that. Both yearly figures are shown under the chart.

Neither estimate allows for maintenance, replacement parts, import and export prices
moving differently from each other, or what the money might have earned elsewhere.

## Extra income

**Extra income** is for money earned on top of your tariff, such as Axle Energy payments
for exporting during grid events. The total counts towards **Return on investment**. It is kept separate
from the cost figures, which stay as what your supplier charges.

- **By hand**: open **Add income or change settings**, and enter the date and amount.
  Choose whether it **counts as** regular (it carries on, such as Axle's monthly
  payment) or one-off (a referral, a bonus). Anything described as Axle starts as regular,
  everything else as one-off; **Edit** an entry to change it. Each entry shows which it is.
  Recorded Axle events are always regular.
- **Automatically, for Axle Energy**: if Home Assistant has Axle's sensors, each export
  event is recorded when it appears. Both set-ups in Axle's Home Assistant guide work: the
  "Axle VPP" integration from HACS (`sensor.axle_start_time`, `sensor.axle_end_time` and
  `sensor.axle_import_export`) and the single `sensor.axle_event` made by the manual set-up.
  The section says whether the sensors were found and whether they are reporting. A few minutes after it ends, the energy exported
  between its start and end is multiplied by the rate you set (100p per kWh to begin with)
  and saved as an **Estimate**.

Axle publishes when events run, but not what they paid. The estimate is every unit
exported during the event at your rate, which may differ from Axle's own calculation. When
you know the real payment, choose **Edit** on the entry and enter it; the estimate label
is then dropped. Changing the rate affects events measured afterwards, not earlier ones.

Only export events are recorded. An event shown while the app was stopped is picked up
from Home Assistant's history when it restarts, for as far back as `backfill_days`.

## Comparing tariffs

**Compare tariffs** shows what your real imports and exports would have cost on other
tariffs, over the last 30 days, 90 days, 12 months or everything stored.

- **By hand**: open **Add a tariff to compare** and enter the prices. Give a standard rate,
  then use **Add a time window** for each period with a different price (a window may run
  past midnight). Up to six windows.
- **Price change on your own tariff**: choose **Copy my current rates**, alter the prices,
  and save. This shows what an announced change would cost over a year of your usage.
- **Look up Octopus Energy prices**: choose your region and a tariff, then **Fill in
  prices**. The form is filled with today's published prices including VAT, with VAT to
  add set to 0. Check the export rate (it is left as your own), then save.
- **Follow published prices**: choose your region and the tariff under "Or follow its
  published prices". Each half hour is then priced at what Octopus published for it at
  the time: every half hour for Agile, or whatever was in force that day for a variable
  tariff such as Flexible Octopus, so past price changes are included. The rates typed in
  cover any half hour without a published price, and the standing charge is always the one
  typed in.

Two costs are shown for each tariff:

- **Net cost** replays your usage exactly as it happened. A tariff whose cheap window
  differs from yours looks dearer here than it would be in practice, because your battery
  and car were charging to suit your current window.
- **With charging moved** also moves the import that went into the battery and the car to
  the tariff's cheapest half hours of the same day, no faster than they have actually
  charged. Everything else stays where it was. It is a best case: it does not check that
  the battery would last until its next charge, so a tariff whose cheap hours fall late in
  the day may do a little worse. It needs the battery charge counter (and the EV charger's,
  if there is one); without them the column shows a dash.

Things to know:

- Looked-up prices are today's. They are not updated afterwards, and earlier months are
  priced at today's rates.
- The lookup covers Octopus Energy only, and "Fill in prices" leaves out tariffs that
  track the wholesale price. Other suppliers do not publish a price list that an app can
  read.
- The price list is only contacted when you open the form or press **Fill in prices**. A
  region letter and tariff code are sent; nothing else.

## Tariff switch planner

Choose a tariff saved under **Compare tariffs** to see the last twelve months on it, month
by month, beside what you paid. Each month has three figures for the other tariff:

- **As it happened** replays your usage unchanged.
- **Charging moved** shifts battery and car charging to the cheapest half hours, without
  checking the battery would last. It is a best case.
- **Planned charging** runs the household again on that tariff. The house and the panels
  behave exactly as recorded; the battery and the car charge from the grid in the tariff's
  cheap times, and the battery then runs the house until it is empty. This is the realistic
  figure.

**Planned, against yours** compares planned charging with the same model run on your own
tariff. A model never matches real life exactly (the note under the table shows how far it
is from what you paid), so comparing the model with itself is the fair test. Read it as the
likely difference, not an exact bill.

### The charging plan

Above the table, the plan says when the battery and the car would charge on the new tariff,
how often the battery would run out before its next cheap time, for how long, how much
would be bought at dearer rates as a result, and which month is hardest.

- A time counts as cheap when its price is in the bottom quarter of that day's range.
- The plan does not hold back charging before a sunny day, so it exports a little more
  than a smart system would.
- **Battery used for the plan**: the usable capacity and fastest charging rate are worked
  out from your readings. Enter your own if they look wrong, or to see what a bigger
  battery would do on that tariff.

## Rate reminders

Under **Tariff rates**, a fixed-price deal can be given the last day its price is
guaranteed (**Price fixed until**). From 30 days before, a notice at the top of the page
says when it ends; after that date it says costs are still on the old rates. The notice
goes once the rates that follow have been entered. A notice also appears when half-hourly
prices could not be fetched.

## Backup and restore

**Download settings** saves everything you have entered as one file: tariff rates, tariffs
to compare, bills, extra income, notes, and the settings for return on investment, the planner
and folded sections.

To restore, choose the file and press **Check file**. The page lists what the file holds;
nothing changes until you press **Replace my settings with this file** and confirm.
Restoring replaces all of the above with the file's contents and removes anything not in
it. It is all or nothing: a damaged file changes nothing.

- Readings are not in the file. They are kept by Home Assistant's own backups, which also
  include these settings, so this file is mainly for moving to another install or keeping
  a copy before a big change.
- The file contains your bill figures and costs. It is saved to the device you download it
  on and sent nowhere else; keep it somewhere private.
- A file saved by a newer version of the app cannot be restored into an older one.

## Older history

**Import older history** fetches hourly history for the energy counters from Home
Assistant's long-term statistics. For the time before Home Assistant has any, add an
export from the mySigen app (.xlsx, hourly or daily). Hourly is much better: with a daily
export the time of day is unknown, so 99% of each day's import is assumed to fall in the
cheap window.

### Getting an hourly export from Sigen AI

The mySigen app's assistant, Sigen AI, can email you the file.

1. Open the mySigen app (or the mySigen web dashboard) and tap the floating Sigen AI icon,
   a small round robot face, to open the chat.
2. Ask for the data, giving the day your system was installed and today's date:

   > Can you export hourly energy data in kWh for grid import, grid export, load, solar
   > generation, battery charge and battery discharge between 29 October 2025 and
   > 9 April 2026?

3. Sigen AI replies with a summary of what it will export. Check that **Granularity** says
   **Hourly**. It may offer daily first; if so, reply "can I have the data in hourly
   granularity".
4. Confirm when it asks whether to proceed. The export only reads data; it changes nothing
   on your system.
5. The file is emailed to your mySigen account's address. A long period takes a few minutes
   to arrive; check the spam folder if it does not. If it arrives as a .zip, unzip it to get
   the .xlsx file.
6. In Energy Tracker, open **Older history > Import older history**, choose the .xlsx file,
   click **Check only** to preview, then **Import**.

It is fine for the export to run past the date Home Assistant's own history starts: the
import uses the file only for the time before that. Importing again with a better file
replaces what the earlier one brought in.

## Security and data

- The dashboard opens through Home Assistant, behind its login. No network port is opened.
- The only outside service contacted is Octopus Energy's public price list: when you use
  the tariff lookup, and every few hours while a tariff (yours or one being compared)
  follows published half-hourly prices.
- The app only reads from Home Assistant. It never changes a device or setting. The
  outdoor temperature is read from Home Assistant too, not from an outside weather service.
- Readings and rates are stored in the app's data folder and are included in Home
  Assistant backups. The app pauses for a few seconds while a backup is taken.

## Storage

The database cannot grow without limit:

- The last `detail_days` (30) are kept in full detail.
- Older readings are thinned to one every 5 minutes.
- Readings older than `keep_years` (10) are deleted.

With the default sensors that levels off at roughly 0.9 GB when polling every 30 seconds,
or 1 GB at every 10 seconds, reached after ten years. The current size is shown at the
bottom of the dashboard. Home Assistant backups include the database.

## Checking it is still collecting

`/healthz` answers with `last_poll_seconds_ago`: how long ago a poll of Home Assistant last
went all the way through (empty before the first). It should stay below a minute or so
with the default `poll_seconds`; a figure that keeps growing means readings are not coming
in, and the add-on's log says why. A poll that fails in an unexpected way is logged in full
and tried again at the next poll: collecting never stops for good.

## Support

This is a personal project shared as it is, with no guarantee of support.

It is free to use. If you would like to say thanks, you can
[buy me a coffee](https://buymeacoffee.com/badpanda).
