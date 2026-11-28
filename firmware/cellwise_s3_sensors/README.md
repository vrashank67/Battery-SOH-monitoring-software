# ESP32-S3 combined sensor firmware

Reads the user's INA226 and ADS1115 together, with no simulated measurements.
Select **Combined / Smart Battery Sorting sketch** in the dashboard after upload.

| Connection | Setting from supplied circuit notes |
|---|---|
| I2C SDA / SCL | GPIO 8 / GPIO 9 |
| INA226 | 0x44 |
| ADS1115 | 0x48, A0, GAIN_ONE, 860 SPS |
| MOSFET command | GPIO 10 held LOW |
| Temperature | Unavailable; sensor not connected |
| USB serial | 115200 baud, USB CDC enabled |

The sensor stream includes INA226 bus voltage/current, ADS1115 A0 voltage, and
the commanded MOSFET state. OFF is a reported GPIO command, not a measurement
of gate voltage. Check the physical gate separately before using a load.

The supplied INA226 settings (0.8 A range, 0.1 ohm shunt) are retained. Verify
the module's actual shunt before relying on loaded-current measurements.
The ADC value is not scaled by an assumed divider ratio. The user's 10 kohm
and 100 ohm values do not identify a verified load or divider arrangement.

## Build

Open `cellwise_s3_sensors.ino` in Arduino IDE with the Rob Tillaart INA226,
Adafruit ADS1X15 and Adafruit BusIO libraries installed. Select ESP32S3 Dev Module
and enable USB CDC on boot. Alternatively, from this directory with PlatformIO:

```text
pio run
pio run --target upload --upload-port COM5
```

Disconnect the battery and dashboard serial connection before uploading.
Reconnect the dashboard with the combined format after the board restarts.

No pulse command is implemented. The fuse/protection and temperature sensor
are incomplete, and the MOSFET part number, actual discharge-load resistance,
power rating and circuit topology have not been verified. The 10 kohm / 100 ohm
divider resistors are not assumed to be a suitable discharge load.

Sensor APIs: [INA226](https://github.com/RobTillaart/INA226),
[ADS1X15](https://github.com/adafruit/Adafruit_ADS1X15).
