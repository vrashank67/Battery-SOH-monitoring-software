// Sensor-only firmware for the user's ESP32-S3 / INA226 / ADS1115 circuit.
// The battery must be disconnected for upload and sensor bring-up.
// No commands, synthetic values, model predictions or discharge pulses.
#include <Arduino.h>
#include <Wire.h>
#include <INA226.h>
#include <Adafruit_ADS1X15.h>

constexpr uint8_t SDA_PIN = 8;
constexpr uint8_t SCL_PIN = 9;
constexpr uint8_t MOSFET_PIN = 10;
constexpr uint8_t INA_ADDRESS = 0x44;
constexpr uint8_t ADS_ADDRESS = 0x48;

// Retained from the user's tested INA226 sketch, not a new measurement of the
// module's shunt. Verify the physical shunt value before relying on loaded amps.
constexpr float SHUNT_OHMS = 0.1f;
constexpr float CURRENT_RANGE_A = 0.8f;

INA226 ina(INA_ADDRESS);
Adafruit_ADS1115 ads;
bool inaReady = false;
bool adsReady = false;
bool calibrated = false;
uint32_t nextSample = 0;

void holdLoadOff() {
  digitalWrite(MOSFET_PIN, LOW);
}

void initializeSensors() {
  inaReady = ina.begin();
  if (inaReady) {
    calibrated = ina.setMaxCurrentShunt(CURRENT_RANGE_A, SHUNT_OHMS) == 0;
    ina.setModeShuntBusContinuous();
  }
  adsReady = ads.begin(ADS_ADDRESS);
  if (adsReady) {
    ads.setGain(GAIN_ONE);
    ads.setDataRate(RATE_ADS1115_860SPS);
  }
  Serial.println(inaReady ? "INA226 detected at 0x44" : "INA226 not detected at 0x44");
  Serial.println(adsReady ? "ADS1115 detected at 0x48" : "ADS1115 not detected at 0x48");
  if (inaReady && !calibrated) Serial.println("INA226 current calibration failed");
}

void setup() {
  // Set the output latch LOW before enabling the pin as an output.
  digitalWrite(MOSFET_PIN, LOW);
  pinMode(MOSFET_PIN, OUTPUT);
  holdLoadOff();
  Serial.begin(115200);
  Wire.begin(SDA_PIN, SCL_PIN);
  Wire.setTimeOut(100);
  delay(1000);
  Serial.println("CELLWISE ESP32-S3 SENSOR MONITOR");
  Serial.println("MOSFET GPIO10 held LOW; discharge disabled");
  initializeSensors();
}

void loop() {
  holdLoadOff();
  if (static_cast<int32_t>(millis() - nextSample) < 0) {
    delay(2);
    return;
  }
  nextSample = millis() + 500;
  // Recheck acknowledgements rather than retaining stale presence flags.
  inaReady = ina.isConnected();
  Wire.beginTransmission(ADS_ADDRESS);
  adsReady = Wire.endTransmission() == 0;
  Serial.println("LIVE SENSOR READINGS");
  Serial.print("INA226 Bus Voltage: ");
  if (inaReady) { Serial.print(ina.getBusVoltage(), 6); Serial.println(" V"); }
  else Serial.println("Unavailable");
  Serial.print("INA226 Current: ");
  if (inaReady && calibrated) { Serial.print(ina.getCurrent_mA() / 1000.0f, 6); Serial.println(" A"); }
  else Serial.println("Unavailable");
  Serial.print("ADS1115 A0 Voltage: ");
  if (adsReady) {
    const int16_t counts = ads.readADC_SingleEnded(0);
    Serial.print(ads.computeVolts(counts), 6);
    Serial.println(" V");
  } else Serial.println("Unavailable");
  Serial.println("MOSFET: OFF");
  Serial.println("Temperature: Unavailable");
  Serial.println("----------------");
  holdLoadOff();
}
