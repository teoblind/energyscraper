# ERCOT LMP Data Dictionary

## Schema

| Column | Type | Description |
|--------|------|-------------|
| `timestamp` | datetime | Interval start time in US/Central (CPT/CST). 15-min intervals for RTM, hourly for DAM. |
| `settlement_point` | string | ERCOT settlement point name (e.g., `HB_HOUSTON`, `LZ_NORTH`, `RESOURCE_NODE_123`). |
| `settlement_type` | string | `DAM` (Day-Ahead Market) or `RTM` (Real-Time Market). |
| `node_type` | string | Classification: `hub`, `load_zone`, or `resource_node`. |
| `lmp` | float | Locational Marginal Price in $/MWh. Can be negative. |
| `energy_component` | float | Energy component of LMP ($/MWh). Available in 5-min SCED data. |
| `congestion_component` | float | Congestion component of LMP ($/MWh). Reflects transmission constraints. |
| `loss_component` | float | Loss component of LMP ($/MWh). Reflects electrical losses. |
| `repeated_hour_flag` | string | `Y` if this is a repeated hour during Fall DST transition, `N` otherwise. |
| `year` | int | Partition column (extracted from timestamp). |
| `month` | int | Partition column (extracted from timestamp). |

## LMP = Energy + Congestion + Loss

The Locational Marginal Price is the sum of three components:
- **Energy**: Marginal cost of serving load at a location ignoring losses and congestion
- **Congestion**: Cost of transmission congestion (positive = constrained, load pays more)
- **Loss**: Cost of electrical losses in delivery

## Settlement Point Types

### Trading Hubs (`HB_` prefix)
Aggregated pricing points representing weighted averages across resource nodes.

| Hub | Description |
|-----|-------------|
| `HB_BUSAVG` | Bus Average Hub |
| `HB_HOUSTON` | Houston Hub |
| `HB_HUBAVG` | Hub Average |
| `HB_NORTH` | North Hub |
| `HB_PAN` | Panhandle Hub |
| `HB_SOUTH` | South Hub |
| `HB_WEST` | West Hub |

### Load Zones (`LZ_` prefix)
Aggregate pricing for load-serving entities in a geographic area.

| Load Zone | Description |
|-----------|-------------|
| `LZ_AEN` | AEP North |
| `LZ_CPS` | CPS Energy (San Antonio) |
| `LZ_HOUSTON` | Houston area |
| `LZ_LCRA` | Lower Colorado River Authority |
| `LZ_NORTH` | North Texas / DFW area |
| `LZ_RAYBN` | Rayburn Country |
| `LZ_SOUTH` | South Texas |
| `LZ_WEST` | West Texas |

### Resource Nodes
Individual pricing nodes at generation resources or substations. ERCOT has ~10,000+ resource nodes. Names vary but typically include the plant/substation name.

## Settlement Types

### DAM (Day-Ahead Market)
- Cleared daily by ERCOT around 13:30 CPT for the next operating day
- 24 hourly intervals
- Financially binding — parties pay/receive DAM prices
- All settlement points participate

### RTM (Real-Time Market)
- Prices set every 5 minutes by SCED (Security Constrained Economic Dispatch)
- Aggregated into 15-minute Settlement Point Prices (SPPs) for settlement
- Reflects actual real-time grid conditions
- Deviation from DAM positions is settled at RTM prices

## Time Conventions

- **Timezone**: US/Central (CST = UTC-6, CDT = UTC-5)
- **Operating Day**: Midnight to midnight Central
- **Hour Ending**: ERCOT uses "Hour Ending" convention:
  - Hour 1 = 00:00-01:00
  - Hour 24 = 23:00-00:00
- **Intervals**: Within each hour, intervals 1-4 represent 15-min periods
  - Interval 1 = :00-:15
  - Interval 2 = :15-:30
  - Interval 3 = :30-:45
  - Interval 4 = :45-:00
- **DST Transitions**:
  - Spring forward: Hour 3 is skipped (Hour 2 → Hour 4)
  - Fall back: Hour 2 repeats. `repeated_hour_flag = Y` marks the second occurrence.

## Negative Prices

Negative LMPs occur when:
1. **Wind oversupply**: West Texas wind exceeds transmission capacity, pushing prices below zero
2. **Minimum generation**: Baseload plants (nuclear) that can't ramp down may bid negative to stay online
3. **Renewable subsidies**: Wind/solar with production tax credits may bid negative (PTC value ~$26/MWh)

Negative prices are most common:
- Overnight (22:00-06:00) when demand is low
- In West Texas and Panhandle (wind-heavy regions)
- During spring/fall when moderate temps reduce demand

## Known Data Gaps

- **Pre-December 2010**: No nodal data. ERCOT operated a zonal market before Dec 1, 2010.
- **Historical annual files (13060/13061)**: Only include hubs and load zones (~15 points), not individual resource nodes.
- **7-day MIS window**: Real-time reports (12300/12301) only available for the last 7 days via MIS.
- **Occasional missing intervals**: Rare but can occur during system events or data processing delays.

## Data Sources

| Report ID | ERCOT ID | Coverage | Granularity | History |
|-----------|----------|----------|-------------|---------|
| 13060 | NP6-785-ER | DAM Hubs & Zones | Hourly | 2010-present |
| 13061 | NP6-785-ER | RTM Hubs & Zones | 15-min | 2010-present |
| 12300 | NP6-788-CD | All nodes (RT LMP) | 5-min | Last 7 days |
| 12301 | NP6-905-CD | All nodes (RT SPP) | 15-min | Last 7 days |
| 12331 | NP4-190-CD | All nodes (DAM SPP) | Hourly | Last 31 days |

## File Sizes (Approximate)

- Historical annual RTM file: ~5-14 MB (ZIP containing XLSX)
- Historical annual DAM file: ~0.2-2 MB (ZIP containing XLSX)
- Real-time 5-min LMP file: ~5-10 KB per interval (ZIP containing CSV)
- Full historical dataset (hubs/zones only): ~200 MB in Parquet
- Full historical dataset (all nodes): ~50+ GB in Parquet
