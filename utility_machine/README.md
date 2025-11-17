# LoRaWAN ChirpStack Decoder with PostgreSQL Integration

This is a configurable LoRaWAN decoder system for ChirpStack that retrieves sensor data via MQTT, decodes it using sensor-specific parameter functions, and logs the data to PostgreSQL.

## Features

- **Modular Sensor Decoders**: Each sensor type has its own decoder class with configurable parameters
- **PostgreSQL Integration**: Automatic logging of decoded sensor data to PostgreSQL database
- **ChirpStack Downlink Support**: Automatic alarm handling with downlink commands
- **Configurable Parameters**: Easy configuration of sensor-specific decoding parameters
- **Extensible Architecture**: Easy to add new sensor types and decoders
- **Comprehensive Logging**: Detailed logging with file and console output

## Supported Sensor Types

1. **Temperature/Humidity (LT-22222-L)**: Configurable temperature and humidity calibration formulas
2. **Liquid Level (LT-22222-L)**: Configurable current-to-depth conversion with linear calibration
3. **Flow Meter (LT-22222-L)**: Configurable flow calculation parameters
4. **Vibration Sensor (SRP)**: Configurable Hz to mm/s conversion
5. **PH Sensor (SRP)**: PH and temperature measurement
6. **Milesight T&H**: JSON-based temperature and humidity sensors

## Installation

1. Install required dependencies:
```bash
pip install -r requirements.txt
```

2. Configure your database and ChirpStack settings in `decode_utility_machine.py`:
```python
# PostgreSQL database configuration
postgres_host = '10.109.38.197'
postgres_database = 'iot'
postgres_user = 'ympimis'
postgres_password = 'ympimis'

# ChirpStack configuration
server = "10.109.32.32"
api_token = "your_api_token_here"
```

## Usage

### Basic Usage

Run the decoder service:
```bash
python decode_utility_machine.py
```

### Adding Custom Sensor Configurations

You can add custom sensor configurations by modifying the `sensor_configs` dictionary in the `LoRaWANDecoderManager` class or by using the configuration API:

```python
from decode_utility_machine import decoder_manager, SensorConfig

# Add a custom temperature sensor configuration
custom_config = SensorConfig(
    sensor_type='TH_LT22222L',
    device_pattern='TH CUSTOM',
    decoder_params={
        'temp_formula': {'a': 75.0, 'b': -70.0, 'offset': -1.5},
        'humi_formula': {'a': 40.0, 'b': -10.0, 'offset': 5.0}
    },
    device_name='Custom Temperature Sensor'
)

decoder_manager.add_sensor_config('TH CUSTOM', custom_config)
```

### Creating New Decoders

To add support for a new sensor type, create a new decoder class:

```python
class CustomSensorDecoder(SensorDecoder):
    def decode(self, hex_data: str, config: SensorConfig) -> SensorData:
        # Your custom decoding logic here
        params = config.decoder_params
        
        # Extract data from hex_data
        raw_value = int(hex_data[0:4], 16)
        
        # Apply calibration from params
        calibrated_value = raw_value * params.get('scale_factor', 1.0)
        
        return SensorData(
            device_id="",  # Will be set by caller
            gateway_id="", # Will be set by caller
            rssi=0,        # Will be set by caller
            snr=0,         # Will be set by caller
            data1=calibrated_value,
            device_name=config.device_name
        )

# Register the decoder
decoder_manager.decoders['CUSTOM_SENSOR'] = CustomSensorDecoder()
```

## Configuration Parameters

### Temperature/Humidity Decoder (TH_LT22222L)

```python
decoder_params = {
    'temp_formula': {
        'a': 72.917,    # Slope coefficient
        'b': -66.875,   # Offset coefficient
        'offset': -2    # Final offset
    },
    'humi_formula': {
        'a': 41.667,    # Slope coefficient
        'b': -12.5,     # Offset coefficient
        'offset': 7     # Final offset
    }
}
```

### Liquid Level Decoder (LL_LT22222L)

```python
decoder_params = {
    'calibration': {
        'current_min': 4.00,        # Minimum current (mA)
        'current_max': 20.0,        # Maximum current (mA)
        'value_min': 0,             # Minimum depth value
        'value_max': 5000,          # Maximum depth value
        'linear_a': 1.00008,        # Linear calibration coefficient A
        'linear_b': -0.4015,        # Linear calibration coefficient B
        'offset': 130               # Final offset
    }
}
```

### Flow Meter Decoder (FM_LT22222L)

```python
decoder_params = {
    'flow_calculation': {
        'current_min': 4.00,        # Minimum current (mA)
        'current_range': 16.0,      # Current range (mA)
        'flow_range': 14,           # Flow range (m3/h)
        'offset': 0.0001           # Minimum flow offset
    }
}
```

### Vibration Decoder (VB_SRP)

```python
decoder_params = {
    'hz_to_mms_factor': 40  # Conversion factor from Hz to mm/s
}
```

## Database Schema

The system expects a PostgreSQL database with the following tables:

### log_lorawan table
```sql
CREATE TABLE log_lorawan (
    id SERIAL PRIMARY KEY,
    device VARCHAR(50),
    gateway VARCHAR(50),
    rssi INTEGER,
    snr FLOAT,
    data1 FLOAT,
    data2 FLOAT,
    data3 FLOAT,
    data4 FLOAT,
    relay1 VARCHAR(1),
    relay2 VARCHAR(1),
    battery FLOAT,
    device_name VARCHAR(100),
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### device_list table (for alarm configuration)
```sql
CREATE TABLE device_list (
    id_device VARCHAR(50) PRIMARY KEY,
    ba1 FLOAT,      -- Upper alarm threshold 1
    bb1 FLOAT,      -- Lower alarm threshold 1
    ba2 FLOAT,      -- Upper alarm threshold 2
    bb2 FLOAT,      -- Lower alarm threshold 2
    otomatis1 INTEGER,  -- Enable automatic alarm 1 (0/1)
    otomatis2 INTEGER   -- Enable automatic alarm 2 (0/1)
);
```

## Alarm Logic

The system supports automatic alarm handling based on sensor thresholds stored in the database:

- When sensor values are within the configured range (bb1 ≤ value < ba1), alarms are deactivated
- When sensor values are outside the range, alarms are activated
- Downlink commands are sent to devices to control relay states

## Logging

The system provides comprehensive logging:
- Log file: `lorawan_decoder.log`
- Console output with timestamps
- Different log levels (INFO, WARNING, ERROR)

## Example Configuration File

See `sensor_config_example.py` for detailed examples of how to:
- Add custom sensor configurations
- Create device-specific configurations
- Implement new decoder types

## Troubleshooting

1. **Database Connection Issues**: Check PostgreSQL connection parameters and ensure the database is accessible
2. **MQTT Connection Issues**: Verify ChirpStack server address and port
3. **Missing Sensor Configurations**: Add appropriate sensor configurations for your device types
4. **Decoding Errors**: Check hex data format and decoder parameters

## Contributing

To add support for new sensor types:
1. Create a new decoder class inheriting from `SensorDecoder`
2. Implement the `decode` method with your sensor-specific logic
3. Register the decoder in the `LoRaWANDecoderManager`
4. Add appropriate sensor configurations

## License

This project is licensed under the MIT License.
