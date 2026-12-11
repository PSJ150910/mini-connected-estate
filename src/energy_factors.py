"""Module 5: the numbers that turn wasted energy into money and carbon.

Keep them in ONE place: when prices change next year you edit this file only.
These are realistic UK figures for a school in 2026, but they are ASSUMPTIONS.
A real energy manager would use the school's own tariff from its bills.
"""

# Price paid per kWh (pounds). UK schools pay "non-domestic" business rates.
ELECTRICITY_GBP_PER_KWH = 0.25
GAS_GBP_PER_KWH = 0.07

# Carbon: kg of CO2-equivalent released per kWh used.
# Source: UK government GHG conversion factors (DESNZ), published every June.
# Grid electricity changes a lot year to year (more wind = lower); gas barely moves.
ELECTRICITY_KG_CO2E_PER_KWH = 0.177
GAS_KG_CO2E_PER_KWH = 0.183

# Heating: how much extra gas a room burns for each degree it is kept too warm.
# A teaching room of ~60 m2 loses about 0.15 kW of heat per degree of difference
# between inside and outside (its "heat loss coefficient"). The boiler is ~90%
# efficient, so it burns a little more gas than the heat it delivers.
ROOM_HEAT_LOSS_KW_PER_C = {
    "default": 0.15,
    "B1-103": 0.45,
    "B2-202": 0.25,
    "B3-304": 0.35,
}
BOILER_EFFICIENCY = 0.90


def electricity_cost(kwh):
    """Extra electricity -> (pounds, kg CO2e)."""
    return round(kwh * ELECTRICITY_GBP_PER_KWH, 2), round(
        kwh * ELECTRICITY_KG_CO2E_PER_KWH, 1
    )


def heating_waste(room_id, excess_degree_hours):
    """Overheating -> extra gas.

    excess_degree_hours = sum of (degrees too warm x hours). Example: a room 5 C too warm
    for 10 hours = 50 degree-hours.  Returns (gas kWh, pounds, kg CO2e).
    """
    kw_per_c = ROOM_HEAT_LOSS_KW_PER_C.get(room_id, ROOM_HEAT_LOSS_KW_PER_C["default"])
    gas_kwh = excess_degree_hours * kw_per_c / BOILER_EFFICIENCY
    return (
        round(gas_kwh, 1),
        round(gas_kwh * GAS_GBP_PER_KWH, 2),
        round(gas_kwh * GAS_KG_CO2E_PER_KWH, 1),
    )
