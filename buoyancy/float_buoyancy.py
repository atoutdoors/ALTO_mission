#!/usr/bin/env python3
"""
Buoyancy model for a profiling float (ALAMO / ALTO style).

Inputs
  - measured mass in air (kg)
  - estimated volume with bladder fully RETRACTED (mL), at reference temp T_ref, 0 dbar
  - bladder (oil) displacement volume when fully inflated (mL)
  - T/S profile CSV (columns: pressure_dbar OR depth_m, temp_C, salinity_psu)

Outputs
  - Reserve buoyancy at the surface, bladder fully inflated
  - Maximum depth (equilibrium depth) with bladder fully retracted
  - Equilibrium depth vs. bladder fraction table, plus a plot

Physics
  Net buoyancy  B(z, f) = rho_sw(S,T,P) * V_float(P,T,f) - m         [kg-equivalent]
  V_float = V_hull*(1 - kh*P)*(1 + ah*(T-Tref)) + f*V_bladder*(1 - ko*P)*(1 + ao*(T-Tref))
  Reserve buoyancy (surface) = B(0, f=1): extra water mass the float would displace if
  pushed fully under. Positive means it floats; freeboard = B / (rho * waterplane area).
  A float sinks until B crosses from negative (above) to positive (below): that stable
  crossing is the equilibrium depth. B crossing the other way is an UNSTABLE equilibrium
  (happens when the hull is more compressible than seawater).
"""
import argparse, sys
import numpy as np

try:
    import gsw
    HAVE_GSW = True
except Exception:
    HAVE_GSW = False


# ---------- seawater density (UNESCO EOS-80, Millero & Poisson 1981; Fofonoff & Millard 1983)
def _rho_w(t):
    return (999.842594 + 6.793952e-2*t - 9.095290e-3*t**2 + 1.001685e-4*t**3
            - 1.120083e-6*t**4 + 6.536332e-9*t**5)

def _rho0(S, t):
    A = 0.824493 - 4.0899e-3*t + 7.6438e-5*t**2 - 8.2467e-7*t**3 + 5.3875e-9*t**4
    B = -5.72466e-3 + 1.0227e-4*t - 1.6546e-6*t**2
    C = 4.8314e-4
    return _rho_w(t) + A*S + B*S**1.5 + C*S**2

def _secant_bulk(S, t, p_bar):
    Kw = 19652.21 + 148.4206*t - 2.327105*t**2 + 1.360477e-2*t**3 - 5.155288e-5*t**4
    K0 = (Kw + S*(54.6746 - 0.603459*t + 1.09987e-2*t**2 - 6.1670e-5*t**3)
          + S**1.5*(7.944e-2 + 1.6483e-2*t - 5.3009e-4*t**2))
    Aw = 3.239908 + 1.43713e-3*t + 1.16092e-4*t**2 - 5.77905e-7*t**3
    A = Aw + S*(2.2838e-3 - 1.0981e-5*t - 1.6078e-6*t**2) + 1.91075e-4*S**1.5
    Bw = 8.50935e-5 - 6.12293e-6*t + 5.2787e-8*t**2
    B = Bw + S*(-9.9348e-7 + 2.0816e-8*t + 9.1697e-10*t**2)
    return K0 + A*p_bar + B*p_bar**2

def density(S, T, P_dbar):
    """In-situ density (kg/m3). S practical salinity, T in-situ degC, P dbar (gauge)."""
    S, T, P = map(np.asarray, (S, T, P_dbar))
    if HAVE_GSW:  # TEOS-10: treat S as SP, T as in-situ t; lon/lat irrelevant here
        SA = gsw.SA_from_SP(S, P, 0.0, 0.0)
        CT = gsw.CT_from_t(SA, T, P)
        return gsw.rho(SA, CT, P)
    p_bar = P/10.0
    r0 = _rho0(S, T)
    return r0/(1.0 - p_bar/_secant_bulk(S, T, p_bar))

def pressure_to_depth(p, lat=30.0):
    """Depth (m) from sea pressure (dbar): Fofonoff & Millard (1983) eq. 25, standard ocean."""
    p = np.asarray(p, float)
    x = np.sin(np.deg2rad(lat))**2
    gr = 9.780318*(1 + (5.2788e-3 + 2.36e-5*x)*x) + 1.092e-6*p
    return ((((-1.82e-15*p + 2.279e-10)*p - 2.2512e-5)*p + 9.72659)*p)/gr

def depth_to_pressure(z, lat=30.0):
    """Sea pressure (dbar) from depth (m): Newton inversion of pressure_to_depth."""
    z = np.asarray(z, float)
    p = z*1.01
    for _ in range(30):
        f = pressure_to_depth(p, lat) - z
        d = (pressure_to_depth(p + 0.01, lat) - pressure_to_depth(p, lat))/0.01
        p = p - f/d
    return p


# ---------- profile handling
def load_profile(path, lat):
    d = np.genfromtxt(path, delimiter=",", names=True, dtype=float, autostrip=True)
    cols = [c.lower() for c in d.dtype.names]
    def col(*names):
        for n in names:
            if n in cols:
                return d[d.dtype.names[cols.index(n)]]
        return None
    P = col("pressure_dbar", "pressure", "p", "pres")
    z = col("depth_m", "depth", "z")
    T = col("temp_c", "temperature", "temp", "t")
    S = col("salinity_psu", "salinity", "sal", "s")
    if T is None or S is None or (P is None and z is None):
        sys.exit("CSV needs columns: (pressure_dbar or depth_m), temp_C, salinity_psu")
    if P is None:
        P = depth_to_pressure(z, lat)
    order = np.argsort(P)
    P, T, S = P[order], T[order], S[order]
    good = np.isfinite(P) & np.isfinite(T) & np.isfinite(S)
    return P[good], T[good], S[good]

def synthetic_profile(n=2001, pmax=2000.0):
    """Generic subtropical profile for demonstration only."""
    P = np.linspace(0, pmax, n)
    T = 4.0 + 20.0*np.exp(-P/300.0) + 2.0*np.exp(-P/1200.0)
    S = 34.6 + 0.9*np.exp(-P/200.0) - 0.15*np.exp(-((P-800)/400.0)**2)
    return P, T, S


# ---------- float model
class Float:
    def __init__(s, mass_kg, vol_ml, bladder_ml, T_ref=20.0, k_hull=3.3e-6, a_hull=8.74e-5,
                 k_oil=0.0, a_oil=0.0, diameter_m=None):
        s.m = mass_kg
        s.V0 = vol_ml*1e-6           # m3
        s.Vb = bladder_ml*1e-6
        s.Tref = T_ref
        s.kh, s.ah, s.ko, s.ao = k_hull, a_hull, k_oil, a_oil   # per dbar, per K
        s.D = diameter_m

    def volume(s, P, T, f):
        dT = T - s.Tref
        return (s.V0*(1 - s.kh*P)*(1 + s.ah*dT)
                + f*s.Vb*(1 - s.ko*P)*(1 + s.ao*dT))

    def net(s, P, T, S, f):
        """Net buoyancy in kg-equivalent (+ = floats up)."""
        return density(S, T, P)*s.volume(P, T, f) - s.m

def crossings(P, B):
    """Return list of (pressure, stable) where B changes sign going down."""
    out = []
    idx = np.where(np.sign(B[:-1])*np.sign(B[1:]) < 0)[0]
    for i in idx:
        p = P[i] - B[i]*(P[i+1]-P[i])/(B[i+1]-B[i])
        out.append((p, B[i] < 0))   # neg above -> pos below = sinks until here = stable
    return out

def p_to_z(p):
    p = np.asarray(p, float)
    return np.interp(p, ZGRID_P, ZGRID_Z)
ZGRID_Z = np.linspace(0, 7000, 7001)
ZGRID_P = depth_to_pressure(ZGRID_Z, 30.0)


def analyze(fl, P, T, S, label=""):
    res = {}
    # dense 1-dbar grid (profile interpolated linearly)
    Pg = np.arange(0, P.max()+1e-9, 1.0)
    Tg, Sg = np.interp(Pg, P, T), np.interp(Pg, P, S)
    # surface reserve (bladder full), surface T/S from shallowest sample
    T0, S0 = T[0], S[0]
    B_sfc = float(fl.net(P[0], T0, S0, 1.0))
    rho0 = float(density(S0, T0, P[0]))
    res["surface_reserve_g"] = B_sfc*1000
    res["surface_reserve_ml"] = B_sfc/rho0*1e6
    res["rho_surface"] = rho0
    if fl.D:
        A = np.pi*fl.D**2/4
        res["freeboard_cm"] = B_sfc/(rho0*A)*100   # approximates a vertical cylinder
    # retracted bladder
    B0 = fl.net(Pg, Tg, Sg, 0.0)
    res["B_retracted"] = (Pg, B0)
    cr = crossings(Pg, B0)
    res["eq_retracted"] = cr
    stable = [c for c in cr if c[1]]
    if B0[0] >= 0 and not stable:
        res["max_depth_status"] = "positively buoyant over whole profile even with bladder retracted (can't dive)"
        res["max_depth_dbar"] = None
    elif stable:
        res["max_depth_dbar"] = stable[0][0]
        res["max_depth_status"] = "ok"
    else:
        res["max_depth_dbar"] = None
        res["max_depth_status"] = f"still negatively buoyant at profile bottom ({Pg[-1]:.0f} dbar): sinks past end of profile"
    res["B_retracted_bottom_g"] = B0[-1]*1000
    # bladder sweep
    fr = np.linspace(0, 1, 3901)   # 0.1 mL steps for a 390 mL bladder
    sweep = []
    for f in fr:
        Bf = fl.net(Pg, Tg, Sg, f)
        c = [x for x in crossings(Pg, Bf) if x[1]]
        if Bf[0] >= 0 and not c:
            sweep.append((f, 0.0, "surface"))
        elif c:
            sweep.append((f, c[0][0], "ok"))
        else:
            sweep.append((f, None, "below profile"))
    res["sweep"] = sweep
    # sensitivity: 1 mL of volume error ~ rho g
    res["oil_neutral_surface_ml"] = float(-fl.net(P[0], T0, S0, 0.0)/rho0*1e6)
    res["sens_g_per_ml"] = rho0/1000
    # bladder volume needed to float at surface / what is the bladder margin
    res["Pg"], res["Tg"], res["Sg"] = Pg, Tg, Sg
    return res

def report(fl, res):
    L = []
    L.append("=== Float buoyancy model ===")
    L.append(f"mass            : {fl.m:.4f} kg")
    L.append(f"hull volume     : {fl.V0*1e6:.1f} mL (bladder retracted, {fl.Tref:.1f} C, 0 dbar)")
    L.append(f"bladder volume  : {fl.Vb*1e6:.1f} mL")
    L.append(f"hull compress.  : {fl.kh:.2e} /dbar   (seawater ~ 4.4e-6 /dbar)")
    L.append(f"EOS             : {'TEOS-10 (gsw)' if HAVE_GSW else 'EOS-80 (built-in)'}")
    L.append("")
    L.append("-- Surface, bladder fully inflated --")
    L.append(f"surface density : {res['rho_surface']:.2f} kg/m3")
    L.append(f"reserve buoyancy: {res['surface_reserve_g']:+.1f} g  ({res['surface_reserve_ml']:+.1f} mL of extra displacement)")
    if "freeboard_cm" in res:
        L.append(f"est. freeboard  : {res['freeboard_cm']:.1f} cm (cylinder approx.)")
    if res["surface_reserve_g"] < 0:
        L.append("  !! NEGATIVE: float will not surface. Reduce mass or increase volume/bladder.")
    L.append(f"oil to be neutral at surface (hull just awash): {res['oil_neutral_surface_ml']:.1f} mL "
             f"({res['oil_neutral_surface_ml']/(fl.Vb*1e6)*100:.0f}% of bladder)")
    L.append("")
    L.append("-- Bladder fully retracted --")
    if res["max_depth_dbar"] is not None:
        p = res["max_depth_dbar"]
        L.append(f"max (equilibrium) depth: {p:.0f} dbar  (~{float(p_to_z(p)):.0f} m)")
    else:
        L.append(f"max depth: {res['max_depth_status']}")
    for p, st in res["eq_retracted"]:
        L.append(f"  crossing @ {p:7.1f} dbar : {'stable' if st else 'UNSTABLE (float runs away deeper)'}")
    L.append(f"net buoyancy at profile bottom, retracted: {res['B_retracted_bottom_g']:+.1f} g")
    L.append("")
    L.append("-- Equilibrium depth vs bladder fraction --")
    L.append(" frac   bladder_mL   depth_dbar")
    for f, p, st in res["sweep"][::390]:
        ps = f"{p:8.0f}" if p is not None else "   >bottom"
        if st == "surface": ps = "  surface"
        L.append(f" {f:4.1f}   {f*fl.Vb*1e6:9.1f}   {ps}")
    L.append("")
    L.append(f"Sensitivity: each 1 mL error in volume = {res['sens_g_per_ml']:.2f} g of buoyancy; "
             f"each 1 g error in mass = 1 g.")
    return "\n".join(L)

def plot(fl, res, path):
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import AutoMinorLocator
    Pg = res["Pg"]
    fig, ax = plt.subplots(2, 2, figsize=(14, 11))
    a0, a1, a2, a3 = ax.ravel()
    a0.plot(res["Tg"], Pg, "r"); a0.set_xlabel("Temperature (C)", color="r")
    t = a0.twiny(); t.plot(res["Sg"], Pg, "b"); t.set_xlabel("Salinity (PSU)", color="b")
    a0.set_ylabel("Pressure (dbar)"); a0.set_title("T/S profile", pad=40)
    cm = plt.cm.viridis
    for k, f in enumerate(np.linspace(0, 1, 11)):
        B = fl.net(Pg, res["Tg"], res["Sg"], f)*1000
        a1.plot(B, Pg, color=cm(k/10), lw=1.2, label=f"{f*fl.Vb*1e6:.0f} mL")
    a1.axvline(0, color="k", lw=1); a1.set_xlabel("Net buoyancy (g)  [+ = rises]")
    a1.set_title("Net buoyancy vs depth (bladder volume, 39 mL steps)")
    sm = plt.cm.ScalarMappable(cmap=cm, norm=plt.Normalize(0, fl.Vb*1e6)); sm.set_array([])
    fig.colorbar(sm, ax=a1, pad=0.02, fraction=0.04).set_label("Bladder oil (mL)")
    sw = res["sweep"]
    oil = np.array([x[0] for x in sw])*fl.Vb*1e6
    dp = np.array([x[1] if x[1] is not None else np.nan for x in sw])
    a2.plot(oil, dp, "k-", lw=1.2)
    a2.set_xlabel("Bladder oil (mL)"); a2.set_ylabel("Equilibrium pressure (dbar)")
    a2.set_title("Equilibrium depth vs oil (0.1 mL steps; 0 = surface)")
    a2.axvline(res["oil_neutral_surface_ml"], color="g", ls="--", lw=1,
               label=f"neutral at surface: {res['oil_neutral_surface_ml']:.0f} mL")
    a2.legend(fontsize=8)
    # zoom on the useful range: oil up to just past surface break-even
    zmax = max(res["oil_neutral_surface_ml"]*1.3, 20)
    m = oil <= zmax
    a3.plot(oil[m], dp[m], "k-", lw=1.2)
    a3.axvline(res["oil_neutral_surface_ml"], color="g", ls="--", lw=1)
    a3.set_xlabel("Bladder oil (mL)"); a3.set_title(f"Zoom: 0-{zmax:.0f} mL")
    for a in (a1, a2, a3):
        a.set_ylabel("Pressure (dbar)" if a is a1 else a.get_ylabel())
    for a in (a0, a1, a2, a3):
        a.invert_yaxis() if a in (a0, a1) else None
        a.grid(True, which="both", alpha=0.3)
        a.xaxis.set_minor_locator(AutoMinorLocator(5)); a.yaxis.set_minor_locator(AutoMinorLocator(5))
    a2.invert_yaxis(); a3.invert_yaxis()
    md = (f"max depth {res['max_depth_dbar']:.0f} dbar" if res["max_depth_dbar"] is not None
          else res["max_depth_status"])
    fig.suptitle(f"Surface reserve {res['surface_reserve_g']:+.0f} g | {md}")
    fig.tight_layout(); fig.savefig(path, dpi=200)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mass-kg", type=float, required=True, help="measured mass in air")
    ap.add_argument("--volume-ml", type=float, required=True, help="volume, bladder retracted, at --t-ref, 0 dbar")
    ap.add_argument("--bladder-ml", type=float, required=True, help="bladder displacement, fully inflated")
    ap.add_argument("--profile", help="CSV with pressure_dbar|depth_m, temp_C, salinity_psu (default: synthetic)")
    ap.add_argument("--lat", type=float, default=30.0, help="latitude for depth->pressure")
    ap.add_argument("--t-ref", type=float, default=20.0, help="temp at which volume was estimated (C)")
    ap.add_argument("--k-hull", type=float, default=3.3e-6, help="hull compressibility per dbar (ALAMO 2016 ballast: 3.3e-6; ALTO lab/APIG report: 2.42e-6)")
    ap.add_argument("--a-hull", type=float, default=8.74e-5, help="hull thermal expansion per K (APIG 8.74e-5; S2A 7.29e-5; 6061-T6 7.03e-5)")
    ap.add_argument("--k-oil", type=float, default=0.0, help="oil compressibility per dbar (0 = APIG model; real oil ~5e-6)")
    ap.add_argument("--a-oil", type=float, default=0.0, help="oil thermal expansion per K (0 = APIG model)")
    ap.add_argument("--diameter-m", type=float, help="hull diameter at waterline, for freeboard estimate")
    ap.add_argument("--target-dbar", type=float, help="park/target pressure: report ballast mass change & oil needed")
    ap.add_argument("--plot", default="float_buoyancy.png")
    a = ap.parse_args()
    P, T, S = load_profile(a.profile, a.lat) if a.profile else synthetic_profile()
    fl = Float(a.mass_kg, a.volume_ml, a.bladder_ml, a.t_ref, a.k_hull, a.a_hull, a.k_oil, a.a_oil, a.diameter_m)
    res = analyze(fl, P, T, S)
    print(report(fl, res))
    if a.target_dbar is not None:
        Tt, St = np.interp(a.target_dbar, P, T), np.interp(a.target_dbar, P, S)
        B = float(fl.net(a.target_dbar, Tt, St, 0.0))
        rt = float(density(St, Tt, a.target_dbar))
        print(f"\n-- Target {a.target_dbar:.0f} dbar (T={Tt:.2f} C, S={St:.2f}, rho={rt:.2f}) --")
        print(f"net buoyancy there, bladder retracted: {B*1000:+.1f} g")
        if B > 0:
            print(f"  too light: add {B*1000:.1f} g of ballast to be neutral at target with bladder retracted")
        else:
            print(f"  heavy: needs {-B/rt*1e6:.1f} mL of oil ({-B/rt*1e6/(fl.Vb*1e6)*100:.0f}% of bladder) to hold target; "
                  f"or remove {-B*1000:.1f} g ballast to be neutral retracted")
    plot(fl, res, a.plot)
    print(f"\nplot written to {a.plot}")

if __name__ == "__main__":
    main()
