"""
link_budget.py — S-Band LEO Downlink Link Budget Calculator

Derives the operational SNR from first principles rather than assuming it
as a free parameter. All values sourced from standard small-sat references.

Reference scenario: 500 km LEO circular orbit, S-band (2.2 GHz) downlink,
1 m parabolic ground antenna (Svalbard-class), 2 W transmit power from a
CubeSat-class platform.
"""

import numpy as np


# ─── Physical Constants ──────────────────────────────────────────────────────
C = 2.998e8          # speed of light, m/s
K_B = 1.38064852e-23 # Boltzmann constant, J/K


def fspl_db(distance_km, freq_hz):
    """Free-Space Path Loss in dB."""
    d_m = distance_km * 1e3
    return 20 * np.log10(d_m) + 20 * np.log10(freq_hz) + 20 * np.log10(4 * np.pi / C)


def antenna_gain_db(diameter_m, freq_hz, efficiency=0.55):
    """Parabolic antenna gain from diameter and frequency."""
    wavelength = C / freq_hz
    A_eff = efficiency * np.pi * (diameter_m / 2) ** 2
    return 10 * np.log10(4 * np.pi * A_eff / wavelength ** 2)


def noise_power_dbw(system_temp_k, bandwidth_hz):
    """Receiver thermal noise floor in dBW."""
    return 10 * np.log10(K_B * system_temp_k * bandwidth_hz)


class LinkBudget:
    """
    Parametric S-band link budget for LEO-to-ground downlink.
    """

    # Default parameters for a CubeSat-class S-band transmitter
    DEFAULTS = dict(
        freq_hz=2.2e9,           # S-band center frequency
        tx_power_w=2.0,          # Transmitter RF output power
        tx_antenna_gain_dbi=6.0, # Patch antenna on satellite
        rx_diameter_m=1.0,       # Ground station dish diameter
        rx_efficiency=0.55,      # Aperture efficiency
        system_temp_k=135.0,     # System noise temperature (low-noise LNA)
        bandwidth_hz=1e6,        # 1 MHz channel bandwidth
        pointing_loss_db=1.0,    # Pointing/polarization mismatch
        atmospheric_loss_db=0.5, # Clear-sky atmospheric absorption at S-band
        rain_margin_db=2.0,      # Rain fade margin (99% availability)
        implementation_loss_db=2.0,  # Modem / ADC imperfections
    )

    def __init__(self, **kwargs):
        params = {**self.DEFAULTS, **kwargs}
        for k, v in params.items():
            setattr(self, k, v)

        self.rx_antenna_gain_dbi = antenna_gain_db(
            self.rx_diameter_m, self.freq_hz, self.rx_efficiency
        )

    def compute_snr(self, slant_range_km):
        """
        Compute received SNR in dB for a given slant range.

        Returns:
            snr_db: float, signal-to-noise ratio in dB
            budget: dict with all intermediate values
        """
        eirp_dbw = (10 * np.log10(self.tx_power_w) + self.tx_antenna_gain_dbi)
        path_loss = fspl_db(slant_range_km, self.freq_hz)

        total_losses = (
            self.pointing_loss_db
            + self.atmospheric_loss_db
            + self.rain_margin_db
            + self.implementation_loss_db
        )

        rx_power_dbw = (
            eirp_dbw
            - path_loss
            + self.rx_antenna_gain_dbi
            - total_losses
        )

        noise_floor = noise_power_dbw(self.system_temp_k, self.bandwidth_hz)
        snr_db = rx_power_dbw - noise_floor

        budget = {
            "eirp_dbw": eirp_dbw,
            "path_loss_db": path_loss,
            "rx_antenna_gain_dbi": self.rx_antenna_gain_dbi,
            "total_losses_db": total_losses,
            "rx_power_dbw": rx_power_dbw,
            "noise_floor_dbw": noise_floor,
            "snr_db": snr_db,
            "slant_range_km": slant_range_km,
        }
        return snr_db, budget

    def snr_at_elevation(self, altitude_km, elevation_deg):
        """
        Compute SNR for a satellite at given altitude and ground-station
        elevation angle. Derives slant range from geometry.
        """
        R_E = 6371.0  # Earth radius km
        el_rad = np.radians(elevation_deg)
        slant = (
            -R_E * np.sin(el_rad)
            + np.sqrt((R_E * np.sin(el_rad)) ** 2
                      + 2 * R_E * altitude_km + altitude_km ** 2)
        )
        return self.compute_snr(slant)

    def print_budget(self, altitude_km=500.0, elevation_deg=10.0):
        """Pretty-print the full link budget."""
        snr, b = self.snr_at_elevation(altitude_km, elevation_deg)
        print(f"\n{'='*60}")
        print(f"  S-Band LEO Downlink Budget  ({self.freq_hz/1e9:.1f} GHz)")
        print(f"{'='*60}")
        print(f"  Altitude:            {altitude_km:.0f} km")
        print(f"  Elevation:           {elevation_deg:.1f}°")
        print(f"  Slant Range:         {b['slant_range_km']:.1f} km")
        print(f"  ─────────────────────────────────────")
        print(f"  Tx Power:            {10*np.log10(self.tx_power_w):.1f} dBW")
        print(f"  Tx Antenna Gain:     {self.tx_antenna_gain_dbi:.1f} dBi")
        print(f"  EIRP:                {b['eirp_dbw']:.1f} dBW")
        print(f"  Free-Space Path Loss:{b['path_loss_db']:.1f} dB")
        print(f"  Rx Antenna Gain:     {b['rx_antenna_gain_dbi']:.1f} dBi")
        print(f"  Total Losses:        {b['total_losses_db']:.1f} dB")
        print(f"  Rx Power:            {b['rx_power_dbw']:.1f} dBW")
        print(f"  Noise Floor:         {b['noise_floor_dbw']:.1f} dBW")
        print(f"  ─────────────────────────────────────")
        print(f"  SNR:                 {snr:.1f} dB")
        print(f"{'='*60}")
        return snr, b


if __name__ == "__main__":
    lb = LinkBudget()

    print("\n── SNR vs Elevation Angle (500 km LEO) ──")
    for elev in [5, 10, 20, 30, 45, 60, 90]:
        snr, _ = lb.snr_at_elevation(500.0, elev)
        print(f"  Elevation {elev:2d}°: SNR = {snr:.1f} dB")

    lb.print_budget(altitude_km=500.0, elevation_deg=10.0)
