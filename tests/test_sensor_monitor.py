"""Check real sketch formats, units, serial framing and simulation exclusion."""

import unittest

from sensor_monitor import ADS_PROFILE, COMBINED_PROFILE, INA_PROFILE, SensorSerialDevice, SensorTextParser


class SensorParserTests(unittest.TestCase):
    def test_joining_mid_frame_waits_for_next_reading(self):
        parser = SensorTextParser(COMBINED_PROFILE)
        for line in ["INA226 Current: -0.000050 A", "ADS1115 A0 Voltage: 0.000375 V",
                     "Temperature: Unavailable", "----------------"]:
            self.assertIsNone(parser.feed(line))
        for line in ["LIVE SENSOR READINGS", "INA226 Bus Voltage: 0.0000 V",
                     "INA226 Current: -0.000050 A", "ADS1115 A0 Voltage: 0.000375 V"]:
            self.assertIsNone(parser.feed(line))
        sample = parser.feed("Temperature: Unavailable")
        self.assertEqual(sample["bus_voltage_v"], 0)
        self.assertEqual(sample["adc_voltage_v"], .000375)

    def test_combined_frame_stays_complete_in_every_profile(self):
        # The screenshot showed a graph with data but empty cards: ADS mode
        # emitted voltage early, then emitted a second temperature-only frame.
        lines = ["LIVE SENSOR READINGS", "INA226 Bus Voltage: 0.00125 V",
                 "INA226 Current: -0.000050 A", "ADS1115 A0 Voltage: 0.000375 V",
                 "MOSFET: OFF", "Temperature: Unavailable", "----------------"]
        for profile in (ADS_PROFILE, INA_PROFILE, COMBINED_PROFILE):
            with self.subTest(profile=profile):
                parser = SensorTextParser(profile)
                samples = []
                for _ in range(3):
                    for line in lines:
                        sample = parser.feed(line)
                        if sample is not None:
                            samples.append(sample)
                self.assertEqual(len(samples), 3)
                for sample in samples:
                    self.assertEqual(sample["bus_voltage_v"], .00125)
                    self.assertEqual(sample["current_a"], -.00005)
                    self.assertEqual(sample["adc_voltage_v"], .000375)
                    self.assertIsNone(sample["temperature_c"])

    def test_actual_ads_sketch(self):
        parser = SensorTextParser(ADS_PROFILE)
        self.assertIsNone(parser.feed("ADC Value: 3"))
        sample = parser.feed("Voltage: 0.0004 V")
        self.assertEqual(sample["adc_counts"], 3)
        self.assertEqual(sample["adc_voltage_v"], .0004)
        self.assertNotIn("bus_voltage_v", sample)
        self.assertNotIn("temperature_c", sample)

    def test_ina_units(self):
        parser = SensorTextParser(INA_PROFILE)
        for line in ["Voltage: 3.8500 V", "Current: 370.000 mA", "Power: 1424.5 mW"]:
            self.assertIsNone(parser.feed(line))
        sample = parser.feed("----------------")
        self.assertAlmostEqual(sample["current_a"], .370)
        self.assertEqual(sample["bus_voltage_v"], 3.85)

    def test_combined_sketch(self):
        parser = SensorTextParser(COMBINED_PROFILE)
        for line in ["INA226 Voltage: 3.85 V", "INA226 Current: 370.0 mA", "ADS1115 Voltage: 1.925 V"]:
            parser.feed(line)
        sample = parser.feed("----------------")
        self.assertEqual(sample["adc_voltage_v"], 1.925)
        self.assertEqual(sample["bus_voltage_v"], 3.85)
        self.assertEqual(sample["current_a"], .37)

    def test_sorting_sketch_excludes_synthetic_results(self):
        parser = SensorTextParser(COMBINED_PROFILE)
        for line in ["LIVE SENSOR READINGS", "INA226 Bus Voltage: 0.0000 V",
                     "ADS1115 A0 Voltage: 0.000500 V", "INA226 Current: 0.000000 A"]:
            parser.feed(line)
        sample = parser.feed("Temperature: Unavailable")
        self.assertEqual(sample["adc_voltage_v"], .0005)
        self.assertIsNone(sample["temperature_c"])
        for line in ["SIMULATED BATTERY RESULTS", "Initial Voltage: 3.850 V", "Current: 0.370 A",
                     "Voltage: 3.85 V", "Temperature: 26 C", "SIMULATED,3.85,3.82,0.37", "================"]:
            self.assertIsNone(parser.feed(line))
        parser.feed("LIVE SENSOR READINGS")
        parser.feed("INA226 Bus Voltage: 0.1000 V")
        next_sample = parser.feed("Temperature: Unavailable")
        self.assertEqual(next_sample["bus_voltage_v"], .1)
        self.assertNotIn("current_a", next_sample)

    def test_invalid_values_and_boot_text(self):
        parser = SensorTextParser()
        for line in ["ESP-ROM:esp32s3", "Voltage: nan V", "Voltage: inf V", "Voltage: broken", ""]:
            self.assertIsNone(parser.feed(line))

    def test_combined_firmware_missing_sensor_and_mosfet(self):
        parser = SensorTextParser(COMBINED_PROFILE)
        for line in ["LIVE SENSOR READINGS", "INA226 Bus Voltage: Unavailable",
                     "INA226 Current: Unavailable", "ADS1115 A0 Voltage: 0.0004 V", "MOSFET: OFF"]:
            self.assertIsNone(parser.feed(line))
        sample = parser.feed("Temperature: Unavailable")
        self.assertIsNone(sample["bus_voltage_v"])
        self.assertIsNone(sample["current_a"])
        self.assertFalse(sample["mosfet_on"])
        self.assertEqual(sample["adc_voltage_v"], .0004)
        self.assertIsNone(parser.feed("----------------"))


class SerialFramingTests(unittest.TestCase):
    def test_partial_lines_and_no_commands(self):
        device = SensorSerialDevice("unused")
        chunks = iter([b"ADC Val", b"ue: 3\nVolt", b"age: 0.0004 V\n"])

        class ReadOnlySerial:
            def readline(self):
                chunk = next(chunks, None)
                if chunk is None:
                    device._stop.set()
                    return b""
                return chunk

        device._serial = ReadOnlySerial()
        device._read_loop()
        samples = device.poll()
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0]["adc_voltage_v"], .0004)
        self.assertEqual(device.raw_lines(), ["ADC Value: 3", "Voltage: 0.0004 V"])
        self.assertFalse(hasattr(device, "start_test"))
        self.assertFalse(hasattr(device, "send"))


if __name__ == "__main__":
    unittest.main()
