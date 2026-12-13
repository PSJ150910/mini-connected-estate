# Greenfield Academy: asset information requirements for handover

**Version 1.0 · 13 Dec 2026 · Owner: estate data team**

This is the agreed list of data the builder must put into the BIM model before the
facilities (FM) team accepts the building. In ISO 19650 language it is our
**AIR (Asset Information Requirements)**. It is written for people here, and the same
rules live in `data/reference/handover_requirements.csv` so a computer can check them
(`data/reference/handover_requirements.ids`).

## 1. Which objects these rules apply to

| Code | Asset type | IFC class in the model | Needs an O&M manual? |
|---|---|---|---|
| AHU | Air handling units | IfcUnitaryEquipment (AIRHANDLER) | Yes |
| BLR | Boilers | IfcBoiler | Yes |
| CAL | Hot water calorifiers | IfcTank (STORAGE) | No |
| DB | Distribution boards | IfcElectricDistributionBoard | No |
| FAP | Fire alarm panels | IfcAlarm | No |
| MTR | Energy meters | IfcFlowMeter | No |
| PV | Solar PV arrays | IfcSolarDevice | Yes |
| LIFT | Lifts | IfcTransportElement (ELEVATOR) | Yes |

The model must contain **at least one** of each. A model with no boilers is not
"a model with no boiler problems"; it is an incomplete model, so it fails.

## 2. What every asset must carry

| Rule | In plain English | Where it lives in IFC | Why the FM team needs it |
|---|---|---|---|
| R01 | Every asset carries its estate ID (like `BLR-01`) in the Tag field | attribute `Tag`, pattern `[A-Z]+-[0-9]{2}` | It is the one ID that links the model to sensors, repairs and certificates (Module 2) |
| R02 | Every asset says who made it | `Pset_ManufacturerTypeInformation.Manufacturer` | To order spare parts and call the right service company |
| R03 | Every asset says which model it is | `Pset_ManufacturerTypeInformation.ModelLabel` | One manufacturer makes many models with different parts |
| R04 | Every asset has its own serial number | `Pset_ManufacturerOccurrence.SerialNumber` | Warranty claims and safety recalls are by serial number |
| R05 | Every asset has an install date, written `YYYY-MM-DD` | `GA_AssetMaintenance.InstallationDate` (IfcDate) | Warranty and expected life both start on the install date |
| R06 | Every asset has a service interval: a whole number of months, 1 to 60 | `GA_AssetMaintenance.ServiceIntervalMonths` (IfcInteger) | The planned maintenance calendar is built from it |
| R07 | Plant with moving parts (AHU, BLR, PV, LIFT) names its O&M manual, a PDF | `GA_AssetMaintenance.OMManual` | Engineers need the manual on site to service the plant safely |

`Pset_...` sets are buildingSMART's standard property sets. `GA_AssetMaintenance` is
our own set (GA = Greenfield Academy). Our own sets never start with `Pset_`, because that
prefix is reserved for the standard.

## 3. What every room must carry

| Rule | In plain English | Where it lives in IFC |
|---|---|---|
| R08 | Every room is named with its room ID, like `B1-101` | attribute `Name`, pattern `B[1-3]-[0-9]{3}` |
| R09 | Every room has a readable name, like "Classroom 1" | attribute `LongName` |
| R10 | Every room has a floor area | `Pset_SpaceCommon.NetPlannedArea` (IfcAreaMeasure) |

## 4. Acceptance rule

The handover **passes** only when every asset type is present and every asset and
room meets every rule above. One gap means **fail**: the contractor fixes it and
sends the model again, and we run the same check again.
