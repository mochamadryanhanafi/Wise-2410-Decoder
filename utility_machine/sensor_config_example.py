"""
Example configuration file for LoRaWAN sensor decoders.
This file shows how to configure different sensor types with their specific parameters.
"""

from decode_utility_machine import SensorConfig, LoRaWANDecoderManager

def setup_custom_sensor_configs():
    """
    Example function showing how to add custom sensor configurations
    """
    
    # Get the global decoder manager
    from decode_utility_machine import decoder_manager
    
    # Example 1: Custom Temperature/Humidity sensor with different calibration
    custom_th_config = SensorConfig(
        sensor_type='TH_LT22222L',
        device_pattern='TH CUSTOM',
        decoder_params={
            'temp_formula': {
                'a': 75.0,      # Different slope coefficient
                'b': -70.0,     # Different offset coefficient  
                'offset': -1.5  # Different final offset
            },
            'humi_formula': {
                'a': 40.0,      # Different slope coefficient
                'b': -10.0,     # Different offset coefficient
                'offset': 5.0   # Different final offset
            }
        },
        device_name='TH Custom Room'
    )
    
    # Add the configuration
    decoder_manager.add_sensor_config('TH CUSTOM', custom_th_config)
    
    # Example 2: Custom Liquid Level sensor with different calibration
    custom_ll_config = SensorConfig(
        sensor_type='LL_LT22222L',
        device_pattern='LL TANK',
        decoder_params={
            'calibration': {
                'current_min': 4.00,
                'current_max': 20.0,
                'value_min': 0,
                'value_max': 3000,      # Different tank depth
                'linear_a': 1.0005,     # Different linear coefficient
                'linear_b': -0.5,       # Different linear offset
                'offset': 100           # Different final offset
            }
        },
        device_name='LL Water Tank'
    )
    
    decoder_manager.add_sensor_config('LL TANK', custom_ll_config)
    
    # Example 3: Custom Flow Meter with different range
    custom_fm_config = SensorConfig(
        sensor_type='FM_LT22222L',
        device_pattern='FM PIPE',
        decoder_params={
            'flow_calculation': {
                'current_min': 4.00,
                'current_range': 16.0,
                'flow_range': 20,       # Different flow range (20 m3/h instead of 14)
                'offset': 0.001
            }
        },
        device_name='FM Main Pipe'
    )
    
    decoder_manager.add_sensor_config('FM PIPE', custom_fm_config)
    
    # Example 4: Custom Vibration sensor with different conversion factor
    custom_vb_config = SensorConfig(
        sensor_type='VB_SRP',
        device_pattern='VB MACHINE',
        decoder_params={
            'hz_to_mms_factor': 50  # Different conversion factor
        },
        device_name='VB Machine Monitor'
    )
    
    decoder_manager.add_sensor_config('VB MACHINE', custom_vb_config)
    
    print("Custom sensor configurations added successfully!")


def add_device_specific_configs():
    """
    Example of adding device-specific configurations based on device EUI
    """
    
    # You can create configurations that match specific device patterns
    # or even specific device EUIs
    
    # Example: Milesight sensors with specific device names
    milesight_configs = {
        '24e124725d022304': SensorConfig(
            sensor_type='TH_MS',
            device_pattern='TH MS',
            decoder_params={},
            device_name='TH Clean Room'
        ),
        '24E124723d491040': SensorConfig(
            sensor_type='TH_MS',
            device_pattern='TH MS',
            decoder_params={},
            device_name='TH CT Solder'
        ),
        '24e124723d381616': SensorConfig(
            sensor_type='TH_MS',
            device_pattern='TH MS',
            decoder_params={},
            device_name='TH Press Plate'
        ),
        '24e124725d480139': SensorConfig(
            sensor_type='TH_MS',
            device_pattern='TH MS',
            decoder_params={},
            device_name='TH Rak Store Bell HTS'
        )
    }
    
    # Add these configurations
    for device_eui, config in milesight_configs.items():
        decoder_manager.add_sensor_config(f'TH MS {device_eui}', config)
    
    print("Device-specific configurations added successfully!")


def create_new_decoder_example():
    """
    Example of how to create a new decoder for a custom sensor type
    """
    
    from decode_utility_machine import SensorDecoder, SensorData
    
    class CustomPressureDecoder(SensorDecoder):
        """Example decoder for a custom pressure sensor"""
        
        def decode(self, hex_data: str, config: SensorConfig) -> SensorData:
            params = config.decoder_params
            
            # Extract pressure data from specific hex positions
            pressure_raw = int(hex_data[10:14], 16) / 1000
            relay1, relay2 = self.extract_relay_data(hex_data)
            
            # Apply custom calibration
            calibration = params.get('pressure_calibration', {
                'scale_factor': 100.0,
                'offset': 0.0,
                'unit_conversion': 1.0
            })
            
            pressure = (pressure_raw * calibration['scale_factor'] + 
                       calibration['offset']) * calibration['unit_conversion']
            
            return SensorData(
                device_id="",
                gateway_id="",
                rssi=0,
                snr=0,
                data1=round(pressure, 2),
                relay1=relay1,
                relay2=relay2,
                device_name=config.device_name
            )
    
    # Register the new decoder
    decoder_manager.decoders['CUSTOM_PRESSURE'] = CustomPressureDecoder()
    
    # Create configuration for the new sensor type
    custom_pressure_config = SensorConfig(
        sensor_type='CUSTOM_PRESSURE',
        device_pattern='PRESS CUSTOM',
        decoder_params={
            'pressure_calibration': {
                'scale_factor': 150.0,
                'offset': -10.0,
                'unit_conversion': 0.001  # Convert to kPa
            }
        },
        device_name='Custom Pressure Sensor'
    )
    
    decoder_manager.add_sensor_config('PRESS CUSTOM', custom_pressure_config)
    
    print("Custom decoder and configuration created successfully!")


if __name__ == "__main__":
    # Run configuration setup
    setup_custom_sensor_configs()
    add_device_specific_configs()
    create_new_decoder_example()
    
    print("\nAll custom configurations have been loaded!")
    print("Available sensor configurations:")
    for pattern in decoder_manager.sensor_configs.keys():
        print(f"  - {pattern}")
