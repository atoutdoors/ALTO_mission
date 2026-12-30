"""What each MRV ALTO/ALAMO mission parameter (MIC 0 code) means, grouped by float state.

Meanings, defaults and ranges come from the ALAMO/S2-H User's Manual v3.6 (MRV Systems, 2017). Entries
marked "not in the v3.6 manual" come from newer firmware (10.x) mission files and MIC 0 output. A code
ending in a digit is per mission phase (DTD0 = DTD for phase 0). Shared with alto_mission_sim.html
(the same table, generated from it). Used by alto_mission_sim.py for the parameter table and range checks.
"""

from __future__ import annotations

SECTIONS = ['Mission', 'Profile and CTD', 'Data encoding', 'Descent', 'Park / drift', 'Ascent', 'Surface', 'Motion sensor', 'Ice avoidance', 'Calibration (factory)', 'Other']

# code -> (section, meaning, manual default, (min, max) or None)
MEANING: dict[str, tuple[str, str, str, tuple | None]] = {
    'SSN': ('Mission', 'float serial number', '', None),
    'MSN': ('Mission', 'mission (dive) number; goes up by one at each new dive, 0 = diagnostic dive', '0', None),
    'MPS': ('Mission', 'mission phase now running (the phase the mission starts in)', '0', (0, 2)),
    'MPC': ('Mission', 'cycles done in the current phase; reset to 0 when a new phase loads', '0', None),
    'MNM': ('Mission', "number of dive cycles to run in this phase, then load phase MNS. A next phase with MNM 0 isn't loaded: an error is logged and the current phase continues", '', (0, 50000)),
    'MNS': ('Mission', "phase to load after this phase's MNM cycles", '', (0, 2)),
    'MDS': ('Mission', 'maximum depth: checked after the descent fall stage; deeper than this during the calibration stage, the float goes straight to ascent', 'ALAMO 1200, S2-H 2000', (0, 3000)),
    'MTC': ('Mission', 'check the start trigger depth before starting (1 = on)', '1', None),
    'MTD': ('Mission', 'start trigger: the mission starts once the float is deeper than this', '10', (0, 2000)),
    'MTT': ('Mission', 'sleep between depth checks while waiting for the start trigger', '30000 ms', (0, 36000000)),
    'MTS': ('Mission', "start-up timeout: if MTD isn't reached by then, the float starts the diagnostic dive and mission by itself", '86400 s (24 h)', (0, 36000000)),
    'APT': ('Mission', 'send the mission parameters automatically at the surface (1 = on)', '1', None),
    'BTM': ('Mission', 'Bluetooth on while waiting for the start trigger (1 = on)', '1', None),
    'DDB': ('Mission', 'skip the diagnostic dive (1 = skip); not in the v3.6 manual', '', None),
    'PNC': ('Mission', 'minimum allowed case pressure; not in the v3.6 manual', '', None),
    'PXC': ('Mission', 'maximum allowed case pressure; not in the v3.6 manual', '', None),
    'CPS': ('Profile and CTD', 'CTD profile on ascent (1 = on)', '1', None),
    'CMS': ('Profile and CTD', 'CTD sensor profiling on/off, sent straight to the sensor', '1', None),
    'CST': ('Profile and CTD', 'CTD sampling type. Firmware 10.x: 1 = bin-average, 2 = raw, 3 = both. The v3.6 manual (older firmware) uses 0 = bin-average, 1 = raw', '1', None),
    'CSP': ('Profile and CTD', 'raw-mode sampling period', '1000 ms', (0, 86400000)),
    'CPB': ('Profile and CTD', 'bin period lower boundary: deepest pressure of this period', '2000 / 1000 / 300 dbar', (0, 65535)),
    'CPN': ('Profile and CTD', 'bin period bin size, in dbar/10 for RBR sensors (20 = 2.0 dbar); 0 = unbinned', '', (0, 65535)),
    'CPP': ('Profile and CTD', 'bin period sampling rate (ms for RBR, dbar for Seabird)', '', (0, 65000)),
    'CRD': ('Profile and CTD', 'raw samples are also returned from this pressure up (bin-average mode only)', '50 dbar', (0, 3000)),
    'CRS': ('Profile and CTD', 'how many raw samples to return from CRD up; 0 = none', '0', (0, 2000)),
    'CTF': ('Profile and CTD', 'profile cut-off pressure; the manual says only Seabird sensors use it', '2 dbar', (0, 1000)),
    'CTL': ('Profile and CTD', 'CTD reset lower limit: the sensor resets if the surface pressure is outside CTL to CTU', '0 dbar', None),
    'CTU': ('Profile and CTD', 'CTD reset upper limit', '2 dbar', None),
    'CTC': ('Profile and CTD', "return the RBR CTD's internal temperature with the profile (1 = on)", '0', None),
    'PPE': ('Profile and CTD', 'salinity post-processing (0 = off, 2 = raw and processed); not in the v3.6 manual', '', None),
    'PPC0': ('Profile and CTD', 'post-processing thermal lag time constant; not in the v3.6 manual', '', None),
    'PPC1': ('Profile and CTD', 'post-processing thermal lag amplitude; not in the v3.6 manual', '', None),
    'PPC2': ('Profile and CTD', 'post-processing temperature time delay; not in the v3.6 manual', '', None),
    'PPC3': ('Profile and CTD', 'post-processing conductivity-temperature coefficient; not in the v3.6 manual', '', None),
    'XAS': ('Data encoding', 'profile compacting algorithm (1 = difference, 2 = curvature)', '2', None),
    'GAP': ('Data encoding', 'profile pressure gain', '25', None),
    'OFP': ('Data encoding', 'profile pressure offset', '10', None),
    'GAT': ('Data encoding', 'profile temperature gain', '1000', None),
    'OFT': ('Data encoding', 'profile temperature offset', '5', None),
    'GAS': ('Data encoding', 'profile salinity gain', '1000', None),
    'OFS': ('Data encoding', 'profile salinity offset', '1', None),
    'GSP': ('Data encoding', 'surface pressure gain', '25', None),
    'OSP': ('Data encoding', 'surface pressure offset', '10', None),
    'GST': ('Data encoding', 'surface temperature gain', '1000', None),
    'OST': ('Data encoding', 'surface temperature offset', '5', None),
    'GSS': ('Data encoding', 'surface salinity gain', '1000', None),
    'OSS': ('Data encoding', 'surface salinity offset', '1', None),
    'SGS': ('Data encoding', 'extra sensor gain (sensor 0 = PAR)', '1000', None),
    'SOS': ('Data encoding', 'extra sensor offset (sensor 0 = PAR)', '5', None),
    'DNS': ('Descent', 'descents done (counter)', '0', None),
    'DTD': ('Descent', 'target park pressure', '300 dbar', (0, 3000)),
    'DSD': ('Descent', 'start stage: sink with the oil valve open until deeper than this (or DST runs out), then start the fall pump. Usually equal to DTD', '20 dbar', (0, 2000)),
    'DST': ('Descent', "start stage timeout: go to the fall stage after this even if DSD isn't reached", '1200 s', (0, 36000)),
    'DFT': ('Descent', 'fall stage: pump time to reach the target depth; the seek algorithm adjusts it for the next dive', '85 s', (0, 36000)),
    'DCT': ('Descent', 'calibration stage: wait this long after the fall pump before seeking', '10800 s', (0, 36000)),
    'DCM': ('Descent', 'calibration (seek) on: 1 = seek DCA times after DCT; 0 = just wait DCT then park', '1', None),
    'DAL': ('Descent', 'depth adjustment algorithm (0 = cal, 1 = seek)', '1', None),
    'DCA': ('Descent', 'number of seek (or cal) attempts in the descent', '3', (0, 10000)),
    'DSW': ('Descent', "wait after each descent seek, even if the seek didn't move the float", '3600 s', (0, 36000)),
    'DCX': ('Descent', 'maximum seek pump time', '1020 s', None),
    'DCP': ('Descent', 'shortest seek pump run worth doing', '5 s', None),
    'DCF': ('Descent', 'shortest seek valve opening worth doing', '5 s', None),
    'DUC': ('Descent', 'seek underdamp control', '1.0', None),
    'DPT': ('Descent', 'seek pump time to move the float 100 m up', '5 s', None),
    'DUT': ('Descent', 'seek valve time to move the float 100 m down', '5 s', None),
    'DPD': ('Descent', 'seek pump time to stop the float rising', '5 s', None),
    'DVT': ('Descent', 'seek: delay between pressure readings to measure velocity', '30 s', None),
    'DVD': ('Descent', 'seek: depth the float must pass after a valve event before DFT is adjusted', '25 dbar', None),
    'DVW': ('Descent', 'seek: wait after a valve event before checking DVD', '300 s', None),
    'DRA': ('Descent', 'fall rate used in the seek calculation when the valve opens to descend (not the sink speed)', '20', None),
    'DRT': ('Descent', 'seek rate-adjustment timeout, used by the float to track adjustments', '0 s', None),
    'DCR': ('Descent', 'cal algorithm calibration rate', '0 s', None),
    'DCD': ('Descent', 'cal algorithm depth delta; not in the v3.6 manual', '', None),
    'DRC': ('Descent', 'cal algorithm rate calculation; not in the v3.6 manual', '', None),
    'DSI': ('Descent', 'sample interval in the descent; descent timeouts must be multiples of it', '5000 ms', (1, 36000000)),
    'DDT': ('Descent', 'store a descent sample at least this often', '600 s', (0, 36000)),
    'DDD': ('Descent', 'store a descent sample every this many dbar', '20 dbar', (0, 2000)),
    'DDS': ('Descent', "diagnostic dive: start the return pump after this long if DDP isn't reached", '3600 s', (0, 36000)),
    'DDP': ('Descent', 'diagnostic dive: start the return pump at this pressure', '100 dbar', (0, 2000)),
    'DDF': ('Descent', 'diagnostic dive: return pump time', '300 s', (0, 36000)),
    'DDC': ('Descent', 'diagnostic dive: wait after the pump', '0 s', (0, 36000)),
    'PFR': ('Descent', 'oil pump flow rate, used by the cal algorithm', '19 cc/min', None),
    'PFC': ('Descent', 'oil volume per dbar, used by the cal algorithm', '0.016 cc/dbar', None),
    'PNS': ('Park / drift', 'parks done (counter)', '0', None),
    'PTO': ('Park / drift', 'park length. PTH or PTD override it', '0 s', (0, 864000)),
    'PTH': ('Park / drift', 'leave park at the next of these UTC hours (bit h = hour h, 4096 = 12:00). Overrides PTO', '0', (0, 16777215)),
    'PTD': ('Park / drift', 'leave park at this date and time (YYYYMMDD HHMMSS), once; then reset to 0. Overrides PTH and PTO', '0', None),
    'PSI': ('Park / drift', 'park sampling interval', '600000 ms', (1, 36000000)),
    'PSA': ('Park / drift', 'park sample mode (0 = average, 1 = raw)', '0', None),
    'PSS': ('Park / drift', 'park sampling scheme (which sensors); not in the v3.6 manual', '', None),
    'PDT': ('Park / drift', 'store a park sample every this long (a multiple of PSI)', '3600 s', (0, 36000)),
    'PFM': ('Park / drift', 'after park, fall to PFD before profiling (1 = on)', '0', None),
    'PFD': ('Park / drift', 'pressure to fall to before profiling (PFM 1)', '0 dbar', (0, 2000)),
    'PFT': ('Park / drift', 'safety timeout for the fall to PFD', '3600 s', (1, 36000)),
    'PFV': ('Park / drift', 'valve time for the fall; above 0 it replaces the time calculated from PFD', '0 s', (0, 36000)),
    'PSM': ('Park / drift', 'seek back to park pressure while parked (1 = on)', '1', None),
    'PST': ('Park / drift', 'park seek interval', '3600 s', (0, 36000)),
    'PSD': ('Park / drift', 'seek early if the float drifts this far from park pressure', '100 dbar', (0, 2000)),
    'PSV': ('Park / drift', 'park seek: delay between pressure readings to measure velocity', '30 s', None),
    'PSW': ('Park / drift', "wait after each park seek; PTO and PTH don't cut it short", '1300 s', (0, 36000)),
    'ASN': ('Ascent', 'ascents done (counter)', '0', None),
    'ARR': ('Ascent', 'target rise rate: the pump cycles on/off while the float rises slower than this', '10 cm/s', (1, 20)),
    'ARC': ('Ascent', 'rise rate calculation adjustment (value/10)', '1.4 RBR, 4.5 Seabird', None),
    'APS': ('Ascent', 'first pump run to start rising; not in the v3.6 manual', '', None),
    'APN': ('Ascent', 'pump on time per ascent pump cycle (multiple of ASI)', '10 s', (0, 36000)),
    'APF': ('Ascent', 'pump off time per ascent pump cycle (multiple of ASI)', '10 s', (0, 36000)),
    'APM': ('Ascent', "maximum oil pump time on ascent; don't change", 'ALAMO 1020 s, S2-H 2400 s', None),
    'ASD': ('Ascent', 'surface reached: the Surface state starts above this pressure', '2 dbar', (0, 2000)),
    'AHD': ('Ascent', 'stall check: if the float is below ASD + AHD it checks its rise rate', '10 dbar', None),
    'AHR': ('Ascent', 'stall check rise rate (value/10)', '1.0 cm/s', None),
    'ASI': ('Ascent', 'sample interval in the ascent', '1000 ms', (1000, 36000000)),
    'ADT': ('Ascent', 'store an ascent sample at least this often', '600 s', (0, 36000)),
    'ADD': ('Ascent', 'store an ascent sample every this many dbar', '10 dbar', (0, 2000)),
    'SFN': ('Surface', 'surfacings done (counter)', '0', None),
    'SSP': ('Surface', 'at the surface, keep profiling and run the oil pump this long first', '20 s', (0, 36000)),
    'SAM': ('Surface', 'air bladder assist at the surface (1 = on)', '1', None),
    'SAO': ('Surface', "air assist timeout; don't change", 'ALAMO 360 s, S2-H 1080 s', None),
    'SAP': ('Surface', "air assist maximum timeout; don't change", 'ALAMO 600 s, S2-H 1200 s', None),
    'SAN': ('Surface', 'air assist minimum pressure (value/10 psi)', '6.5 psi', None),
    'SAX': ('Surface', 'air assist maximum pressure (value/10 psi)', '7.5 psi', None),
    'SGT': ('Surface', 'GPS timeout, used twice per surfacing (before and after Iridium)', '15 min', (0, 50)),
    'SPT': ('Surface', 'collect surface CTD samples this long after the air assist', '600 s', (0, 36000)),
    'SSI': ('Surface', 'surface sample interval', '5000 ms', (1, 36000000)),
    'SDS': ('Surface', 'store a surface sample every this long', '600 s', (0, 36000)),
    'SET': ('Surface', 'Iridium send/receive timeout; 0 = no satellite', '15 min', (0, 255)),
    'SST': ('Surface', 'maximum time at the surface; not in the v3.6 manual', '', None),
    'SSA': ('Surface', 'surface sample averaging; not in the v3.6 manual', '', None),
    'SDC': ('Surface', 'surface pressure compensation added to sensor readings', '-10 dbar', None),
    'SBM': ('Surface', 'beacon mode: the float sends GPS and listens for commands every SBT until told to stop by a remote command (1 = on)', '0', None),
    'SBT': ('Surface', 'beacon interval', '300 s', None),
    'MAM': ('Motion sensor', 'states that collect motion data (1 surface, 2 descent, 4 park, 8 ascent)', '0', None),
    'MAP': ('Motion sensor', 'time between motion storage intervals', '600 s', None),
    'MAT': ('Motion sensor', 'motion sampling intervals and duration (stores about 5 min at most)', '1 × 300 s', None),
    'ACA': ('Motion sensor', 'accelerometer scale (g)', '2', None),
    'ACG': ('Motion sensor', 'gyroscope scale (deg/s)', '250', None),
    'ACR': ('Motion sensor', 'accelerometer sample rate (Hz)', '4', None),
    'ICM': ('Ice avoidance', 'ice mode (0 = off, 1 = min temp, 2 = mean temp, 3 = median temp)', '0', None),
    'IMM': ('Ice avoidance', 'winter months mask (bit 0 = January)', '0', None),
    'ICA': ('Ice avoidance', 'surface attempts in surface search (summer/winter)', '10', None),
    'ICB': ('Ice avoidance', 'cycles between surface search attempts', '1', None),
    'ICN': ('Ice avoidance', 'ice temperature window: shallowest pressure', '20 dbar', None),
    'ICX': ('Ice avoidance', 'ice temperature window: deepest pressure', '40 dbar', None),
    'ICS': ('Ice avoidance', 'ice temperature sample interval', '30 s', None),
    'ICT': ('Ice avoidance', 'ice temperature threshold (value/100 °C)', '-1.65 °C', None),
    'ICD': ('Ice avoidance', 'surface search hold pressure', '50 dbar', None),
    'ICO': ('Ice avoidance', 'surface search hold valve time', '1 s', None),
    'ICR': ('Ice avoidance', 'surface search hold time', '120 min', None),
    'ICG': ('Ice avoidance', 'seek during the surface search hold (1 = on)', '0', None),
    'IMT': ('Ice avoidance', 'urgency: queued-message percentage', '70 %', None),
    'ILT': ('Ice avoidance', 'urgency: days since last transmit', '180 d', None),
    'IUE': ('Ice avoidance', 'urgency exit (0 = send all, 1 = threshold)', '0', None),
    'ISS': ('Ice avoidance', 'surface search mode (0 off, 1 always, 2 urgency)', '2', None),
    'ISM': ('Ice avoidance', 'surface search test (0 depth, 1 GPS, 2 salinity)', '1', None),
    'IST': ('Ice avoidance', 'surface search salinity threshold (value/100 PSU)', '0.2 PSU', None),
    'ISO': ('Ice avoidance', 'surface search timeout', '180 s', None),
    'ISP': ('Ice avoidance', 'profile on later surface attempts (1 = on)', '0', None),
    'ICF': ('Ice avoidance', 'ice-free cycles mask', '0', None),
    'ICW': ('Ice avoidance', 'ice freeze cycles mask', '0', None),
    'ISA': ('Ice avoidance', 'ice descent seek attempts; not in the v3.6 manual', '', None),
    'ISD': ('Ice avoidance', 'ice descent seek pressure delta; not in the v3.6 manual', '', None),
    'ISV': ('Ice avoidance', 'ice descent seek velocity timeout; not in the v3.6 manual', '', None),
    'ISW': ('Ice avoidance', 'ice descent seek wait; not in the v3.6 manual', '', None),
    'IAT': ('Ice avoidance', 'ice descent seek timeout; not in the v3.6 manual', '', None),
    'PBL': ('Calibration (factory)', 'battery ADC count at 12 V', '', None),
    'PBH': ('Calibration (factory)', 'battery ADC count at 14 V', '', None),
    'PP0': ('Calibration (factory)', 'oil pump current ADC at 0 mA', '', None),
    'PP1': ('Calibration (factory)', 'oil pump current ADC at 1000 mA', '', None),
    'PVL': ('Calibration (factory)', '12 V rail ADC at 12 V', '', None),
    'PVH': ('Calibration (factory)', '12 V rail ADC at 14 V', '', None),
    'PV0': ('Calibration (factory)', 'case vacuum ADC at 0 inHg', '', None),
    'PV5': ('Calibration (factory)', 'case vacuum ADC at 5 inHg', '', None),
    'PC0': ('Calibration (factory)', '12 V current ADC at 0 mA', '', None),
    'PC1': ('Calibration (factory)', '12 V current ADC at 1000 mA', '', None),
}

# "Factory-set - do not use" in the ALAMO/ALTO piloting manual v0.7 (P-MRVSystems_ALAMO_ALTO_Piloting_Manual).
FACTORY = set("ACL AHD AHR APF APM ARC ASN CTF CTI CTL CTP CTU DCF DCP DCR DCX DDC DDF DDP DDS DNS DPD DPT DRA DUC DUT "
              "DVD DVT DVW MDS MSN MTC MTT PBH PBL PFC PFR PNS PSV PSW PVH PVL SAM SAN SAO SAP SAX SDC SFN SPT XAS".split())

# Units for codes whose mission-file line leaves out the [unit] comment.
DEFAULT_UNITS = {'PTO': 'sec', 'PTD': '', 'PSI': 'msec', 'DCT': 'sec', 'PFT': 'sec', 'SST': 'sec', 'DRA': 'dbar/sec', 'ASD': 'dBar', 'DFT': 'sec', 'DST': 'sec', 'DSW': 'sec', 'PST': 'sec', 'PSW': 'sec', 'SSP': 'sec', 'SAO': 'sec', 'SPT': 'sec', 'DDS': 'sec', 'DDF': 'sec', 'DDC': 'sec', 'MTT': 'msec'}

# Codes alto_mission_sim.py reads, and the value it uses when the mission doesn't give one (manual defaults).
SIM_USES: dict[str, str] = {'MPS': '0', 'MNM': '1', 'MNS': 'same phase', 'MDS': '2000', 'MTC': '1', 'MTD': '10', 'MTT': '30000', 'MTS': '86400', 'DDB': '0', 'DDS': '3600', 'DDP': '100', 'DDF': '300', 'DDC': '0', 'DTD': '300', 'DSD': '20', 'DST': '1200', 'DFT': '85', 'DCT': '10800', 'DCM': '1', 'DCA': '3', 'DSW': '3600', 'PTO': '0', 'PTH': '0', 'PTD': '0', 'PSM': '1', 'PST': '3600', 'PSW': '1300', 'PSI': '600000', 'PDT': '3600', 'PFM': '0', 'PFD': '0', 'PFT': '3600', 'ARR': '10', 'ASD': '2', 'SSP': '20', 'SAM': '1', 'SAO': '1080', 'SGT': '15', 'SPT': '600', 'SET': '15', 'SST': 'no limit', 'CPS': '1', 'CST': '1', 'CTF': '2', 'CSP': '1000', 'CPB': '', 'CPN': '', 'CPP': '', 'CRD': '50', 'CRS': '0', 'DDD': '20', 'DDT': '600', 'ADD': '10', 'ADT': '600', 'DSI': '5000', 'ASI': '1000', 'SSI': '5000', 'SDS': '600'}


def base_code(code: str) -> tuple[str, str]:
    """'DTD2' -> ('DTD', '2'); 'PPC1' stays whole (it has its own entry); 'SSN' -> ('SSN', '')."""
    if code in MEANING:
        return code, ""
    stem = code.rstrip("0123456789")
    return stem, code[len(stem):]


def manual_range(code: str) -> tuple | None:
    return MEANING.get(base_code(code)[0], ("", "", "", None))[3]


def describe(code: str, fallback: str = "") -> tuple[str, str]:
    """(section, meaning) for a code, with ' (phase n)' for per-phase codes and the manual's default/range."""
    stem, idx = base_code(code)
    section, meaning, default, rng = MEANING.get(stem, ("Other", fallback.replace("_", " ") or "(not documented here)", "", None))
    if idx:
        meaning += (f" (period {idx})" if stem in ("CPB", "CPN", "CPP")
                    else f" ({('summer', 'winter')[int(idx)] if idx in ('0', '1') else 'season ' + idx})"
                    if stem in ("ICD", "ICR", "ICA", "ICB", "ISS", "ILT", "IMT", "IUE", "ICO", "ICG") else f" (phase {idx})")
    extra = "; ".join(x for x in (f"default {default}" if default else "", f"range {rng[0]} to {rng[1]}" if rng else "") if x)
    return section, meaning + (f" [manual: {extra}]" if extra else "")
