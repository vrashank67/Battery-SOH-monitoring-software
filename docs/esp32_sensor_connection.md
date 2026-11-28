# Connecting the current ESP32 sensor sketches

The dashboard can read the existing Arduino text output without uploading
firmware or sending any serial commands. The sensor monitor has no pulse controls.

## Connect

1. Close Arduino Serial Monitor and Serial Plotter so the USB serial port is free.
2. Run the dashboard and open **Hardware interface**.
3. Select the format of the sketch currently running on the board.
4. Select the USB serial port and **115200** baud, then press **Connect**.

On the laptop used for integration, the ESP32-S3 was detected as **COM5** and
sent `ADC Value: 3` / `Voltage: 0.0004 V` style messages. Select
**ADS1115 voltage sketch** for this output. Port numbers can change.

To read INA226 and ADS1115 together, use the
[combined ESP32-S3 sensor firmware](../firmware/cellwise_s3_sensors/README.md),
then select **Combined / Smart Battery Sorting sketch**. This sketch uses
GPIO 8/9 for I2C, retains addresses 0x44/0x48 and commands GPIO 10 LOW. The
reported MOSFET OFF state is a GPIO command, not a measured gate voltage.

## Supported formats

| Dashboard choice | Arduino output |
|---|---|
| ADS1115 voltage sketch | `ADC Value: ...` followed by `Voltage: ... V` |
| INA226 voltage/current sketch | `Voltage: ... V`, `Current: ... mA`, `Power: ... mW`, separator |
| Combined / Smart Battery Sorting sketch | Named INA226/ADS1115 readings and separators, or `LIVE SENSOR READINGS` blocks |

Readings update automatically. Select a measurement for the graph, download
received samples as CSV, or expand **Raw serial output** to inspect device text.
The graph and exports contain received samples, not generated measurements.

## Measurement meaning

- ADS1115 voltage is the voltage at **A0**. It is not multiplied by an assumed
  divider ratio or presented as battery voltage.
- INA226 current reported in mA is converted to A. Missing fields show a dash.
- The temperature sensor is not connected. No temperature is invented or filled in.
- Blocks marked `SIMULATED` in the supplied sorting sketch are excluded from
  the live graphs and sensor CSV. Its reuse probability is not battery SOH.
- The existing NASA model uses full-discharge features; it is not applied to
  the live ADC or pulse readings.

The fuse/protection circuit is unfinished. Use this USB sensor check with the
battery and load disconnected. The read-only dashboard sends no commands.
The optional combined firmware retains the supplied sensor pin assignments and
calibration settings and holds the MOSFET output LOW.

Disconnect the dashboard before opening Serial Monitor or uploading a sketch.
After switching sketches, select the matching format and reconnect.
