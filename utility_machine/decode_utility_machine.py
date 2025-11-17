import paho.mqtt.client as mqtt
import json
import base64
import binascii
import os
import sys
import time
import threading
import struct
import psycopg2
import logging
from typing import Dict, Any, Optional, Callable
from dataclasses import dataclass
from abc import ABC, abstractmethod
import crcmod

import grpc
from chirpstack_api import api
from datetime import datetime, timedelta, timezone


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('lorawan_decoder.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Configuration
server = "10.109.32.32"  # IP Server PC Chirpstack
server_downlink = server + ":8080"  # Address Downlink

# PostgreSQL database configuration
postgres_host = '10.109.38.197'
postgres_database = 'iot'
postgres_user = 'ympimis'
postgres_password = 'ympimis'

api_token = "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJhdWQiOiJjaGlycHN0YWNrIiwiaXNzIjoiY2hpcnBzdGFjayIsInN1YiI6ImYwMDRlZWY4LTU5ODUtNGUwYi1hZjY5LTYzNjE1NmJmZjg2OCIsInR5cCI6ImtleSJ9.OxVSIIv2hHiE9Gz39WoUUlci0I4h5x6-ADhtxQtar94"

start_printtime = datetime.now()
start_upnormaltime = datetime.now()
timer_print = timedelta(minutes=1)
timer_upnormal = timedelta(minutes=5)
upnormal = 1


@dataclass
class SensorData:
    """Data class to hold decoded sensor values"""
    device_id: str
    gateway_id: str
    rssi: int
    snr: float
    data1: Optional[float] = None
    data2: Optional[float] = None
    data3: Optional[float] = None
    data4: Optional[float] = None
    relay1: Optional[str] = None
    relay2: Optional[str] = None
    battery: Optional[float] = None
    device_name: str = ""
    timestamp: datetime = None

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()


@dataclass
class SensorConfig:
    """Configuration for sensor decoding parameters"""
    sensor_type: str
    device_pattern: str
    decoder_params: Dict[str, Any]
    device_name: str = ""
    alarm_config: Optional[Dict[str, Any]] = None


class SensorDecoder(ABC):
    """Abstract base class for sensor decoders"""
    
    @abstractmethod
    def decode(self, hex_data: str, config: SensorConfig) -> SensorData:
        """Decode hex data based on sensor configuration"""
        pass
    
    def extract_relay_data(self, hex_data: str, relay_position: int = 16) -> tuple:
        """Extract relay status from hex data"""
        try:
            relay = bin(int(hex_data[relay_position:relay_position+2], 16))[2:].zfill(8)
            return relay[0], relay[1]
        except (ValueError, IndexError):
            return "0", "0"


class TemperatureHumidityDecoder(SensorDecoder):
    """Decoder for Temperature and Humidity sensors (LT-22222-L)"""
    
    def decode(self, hex_data: str, config: SensorConfig) -> SensorData:
        params = config.decoder_params
        
        # Extract raw values
        temp_raw = int(hex_data[:4], 16) / 1000
        humi_raw = int(hex_data[4:8], 16) / 1000
        relay1, relay2 = self.extract_relay_data(hex_data)
        
        # Apply calibration formulas from config
        temp_formula = params.get('temp_formula', {'a': 72.917, 'b': -66.875, 'offset': -2})
        humi_formula = params.get('humi_formula', {'a': 41.667, 'b': -12.5, 'offset': 7})
        
        result_temp = round((temp_formula['b'] + temp_formula['a'] * temp_raw) + temp_formula['offset'], 1)
        result_humi = round((humi_formula['b'] + humi_formula['a'] * humi_raw) + humi_formula['offset'], 1)
        
        if result_humi < 0:
            result_humi = 0.0
            
        return SensorData(
            device_id="",  # Will be set by caller
            gateway_id="",  # Will be set by caller
            rssi=0,  # Will be set by caller
            snr=0,  # Will be set by caller
            data1=result_temp,
            data2=result_humi,
            relay1=relay1,
            relay2=relay2,
            device_name=config.device_name
        )


class LiquidLevelDecoder(SensorDecoder):
    """Decoder for Liquid Level sensors (LT-22222-L)"""
    
    def decode(self, hex_data: str, config: SensorConfig) -> SensorData:
        params = config.decoder_params
        
        # Extract raw value
        liqlevel_raw = int(hex_data[8:12], 16) / 1000
        relay1, relay2 = self.extract_relay_data(hex_data)
        
        # Apply calibration from config
        calibration = params.get('calibration', {
            'current_min': 4.00, 'current_max': 20.0,
            'value_min': 0, 'value_max': 5000,
            'linear_a': 1.00008, 'linear_b': -0.4015, 'offset': 130
        })
        
        # Convert current to depth
        liqlevel = ((liqlevel_raw - calibration['current_min']) / 
                   (calibration['current_max'] - calibration['current_min'])) * \
                   (calibration['value_max'] - calibration['value_min']) + calibration['value_min']
        
        # Apply linear calibration
        liqlevel = (calibration['linear_a'] * liqlevel + calibration['linear_b']) + calibration['offset']
        result_liqlevel = round(liqlevel, 1)
        
        if result_liqlevel < 0:
            result_liqlevel = 0.0
            
        return SensorData(
            device_id="",
            gateway_id="",
            rssi=0,
            snr=0,
            data1=result_liqlevel,
            relay1=relay1,
            relay2=relay2,
            device_name=config.device_name
        )


class FlowMeterDecoder(SensorDecoder):
    """Decoder for Flow Meter sensors (LT-22222-L)"""
    
    def decode(self, hex_data: str, config: SensorConfig) -> SensorData:
        params = config.decoder_params
        
        # Extract raw value
        velocity_raw = int(hex_data[8:12], 16) / 1000
        relay1, relay2 = self.extract_relay_data(hex_data)
        
        # Apply flow calculation from config
        flow_config = params.get('flow_calculation', {
            'current_min': 4.00, 'current_range': 16.0, 'flow_range': 14, 'offset': 0.0001
        })
        
        flow = ((velocity_raw - flow_config['current_min']) / flow_config['current_range']) * \
               flow_config['flow_range'] + flow_config['offset']
        result_flow = round(flow, 2)
        
        if result_flow < 0:
            result_flow = 0.0
            
        return SensorData(
            device_id="",
            gateway_id="",
            rssi=0,
            snr=0,
            data1=result_flow,
            relay1=relay1,
            relay2=relay2,
            device_name=config.device_name
        )


class VibrationDecoder(SensorDecoder):
    """Decoder for Vibration sensors (SRP)"""
    
    def decode(self, hex_data: str, config: SensorConfig) -> SensorData:
        params = config.decoder_params
        print("hex_data: " + hex_data)
        
        # Extract vibration data
        vb_hz = int(hex_data[22:26])
        vb_mms = int(round(vb_hz / params.get('hz_to_mms_factor', 40), 1))
        relay1, relay2 = self.extract_relay_data(hex_data)
        
        return SensorData(
            device_id="",
            gateway_id="",
            rssi=0,
            snr=0,
            data1=vb_hz,
            data2=vb_mms,
            relay1=relay1,
            relay2=relay2,
            device_name=config.device_name
        )

class VibrationWISE2410Decoder(SensorDecoder):
    """
    Decoder untuk sensor Vibrasi (WISE-2410).
    """

    def _crc8_ccitt(self, data, init=0xFF, poly=0x07):
        """
        Menghitung CRC-8-CCITT (Poly: x^8 + x^2 + x + 1, Init: 0xFF)
        """
        crc = init
        for byte in data:
            crc ^= byte
            for _ in range(8):
                if crc & 0x80:
                    crc = ((crc << 1) & 0xFF) ^ poly
                else:
                    crc = (crc << 1) & 0xFF
        return crc

    def _parse_temperature(self, data):
        """
        Parses Sensor Data
        """
        parsed = {"type": "Temperature"}
        try:
            ch_mask = data[0]
            parsed["channel"] = (ch_mask >> 5) & 0x07
            mask = ch_mask & 0x1F
            ptr = 1 
            if mask & 0x01: 
                ptr += 1
                
            if mask & 0x02: 
                ptr += 2
                
            if mask & 0x04: 
                raw_val = struct.unpack('<i', data[ptr:ptr+4])[0] 
                parsed["value_celsius"] = raw_val * 0.001
                ptr += 4
            
            if mask & 0x08: 
                ptr += 4
            
            if mask & 0x10: 
                ptr += 4
                
        except Exception as e:
            logger.warning(f"[WISE-2410] Gagal parse temperature: {e}")
        return parsed

    def _parse_accelerometer(self, data, sensor_range):
        """
        Parses Sensor Data -> Accelerometer (Range: 0x4, 0x5)
        """
        unit_g_or_ms2 = "g" if sensor_range == 0x4 else "m/s^2"
        parsed = {
            "type": f"Accelerometer ({unit_g_or_ms2})",
            "axes_data": {}
        }
        
        try:
            axis_mask_byte = data[0]
            mask = axis_mask_byte & 0x1F
            
            axes = []
            if axis_mask_byte & 0x80: axes.append("X")
            if axis_mask_byte & 0x40: axes.append("Y")
            if axis_mask_byte & 0x20: axes.append("Z")
            parsed["axes_present"] = axes
            
            ptr = 1 

            if not (mask & 0x01): # Format Mask A
                extend_mask_a = data[ptr]
                ptr += 1
                
                has_event = bool(mask & 0x02)
                has_vel = bool(extend_mask_a & 0x01)
                has_peak_ac = bool(extend_mask_a & 0x02)
                has_rms_ac = bool(extend_mask_a & 0x04)
                
                peak_rms_unit = 0.001 if sensor_range == 0x4 else 0.01
                peak_rms_unit_str = "g" if sensor_range == 0x4 else "m/s^2"
                
                for axis in axes:
                    axis_data = {}
                    if has_event:
                        ptr += 2 # Skip event data
                    
                    if has_vel:

                        raw_val = struct.unpack('<H', data[ptr:ptr+2])[0]
                        axis_data["velocity_mm_s"] = raw_val * 0.01
                        ptr += 2

                    if has_peak_ac:
                        ptr += 2 
                    if has_rms_ac:

                        raw_val = struct.unpack('<H', data[ptr:ptr+2])[0]
                        axis_data[f"rms_ac_{peak_rms_unit_str}"] = raw_val * peak_rms_unit
                        ptr += 2

                    parsed["axes_data"][axis] = axis_data
        except Exception as e:
            logger.warning(f"[WISE-2410] Gagal parse accelerometer: {e}")
            
        return parsed

    def _parse_device_data(self, data):
        """
        Parses Device Data (I/O Type: 0x6)
        """
        parsed = {"type": "Device Data"}
        try:
            mask = data[0]
            ptr = 1
            
            if mask & 0x08: # Bit 3: Battery voltage
                raw_val = struct.unpack('<H', data[ptr:ptr+2])[0]
                parsed["battery_voltage_V"] = raw_val * 0.001
                ptr += 2
        except Exception as e:
             logger.warning(f"[WISE-2410] Gagal parse device data: {e}")
            
        return parsed

    def _parse_wpayload(self, payload_bytes):
        """
        Parses the WISE LPWAN Payload (WPayload)
        """
        ptr = 0
        parsed_chunks = []
        
        while ptr < len(payload_bytes):
            try:
                type_range_byte = payload_bytes[ptr]
                io_type = (type_range_byte >> 4) & 0x0F
                
                if (ptr + 1) >= len(payload_bytes):
                    logger.warning("[WISE-2410] Payload berakhir tiba-tiba saat membaca length.")
                    break
                    
                length = payload_bytes[ptr + 1]
                data_chunk = payload_bytes[ptr + 2 : ptr + 2 + length]

                if len(data_chunk) < length:
                    logger.warning(f"[WISE-2410] Chunk data korup: diharapkan {length} bytes, didapat {len(data_chunk)}")
                    break

                if io_type == 0x5: # Sensor data
                    sensor_range = type_range_byte & 0x0F
                    if sensor_range == 0x0: # Temperature
                        parsed_data = self._parse_temperature(data_chunk)
                    elif sensor_range in [0x4, 0x5]: # Accelerometer
                        parsed_data = self._parse_accelerometer(data_chunk, sensor_range)
                    else:
                        parsed_data = {"type": "Unknown Sensor", "range": sensor_range}
                    parsed_chunks.append(parsed_data)
                    
                elif io_type == 0x6: # Device data
                    parsed_data = self._parse_device_data(data_chunk)
                    parsed_chunks.append(parsed_data)
                    
                else:
                    parsed_chunks.append({"type": f"Unknown I/O Type {io_type}"})

                ptr += (2 + length)
            except IndexError:
                logger.error(f"[WISE-2410] Error parsing wpayload chunk at ptr {ptr}. Payload shorter than expected.")
                break 
            except Exception as e:
                logger.error(f"[WISE-2410] Error di wpayload chunk: {e}")
                if 'length' in locals():
                    ptr += (2 + length) 
                else:
                    break 
                
        return parsed_chunks

    def decode(self, hex_data, config: SensorConfig) -> SensorData:
        """
        Fungsi decode utama 
        """
        logger.info(f"--- [WISE-2410] Decoding hex_data: {hex_data} ---")

        try:
            data = bytes.fromhex(hex_data)
        except (ValueError, TypeError) as e:
            logger.error(f"[WISE-2410] Error decoding Hex: {e}")
            return SensorData(
                device_id="", gateway_id="", rssi=0, snr=0, data1=None, 
                data2="Hex Decode Error", device_name=config.device_name
            )

        try:
            frame_control = data[0]
            first_seg = (frame_control >> 7) & 0x01
            addr_mode = (frame_control >> 2) & 0x03
            version = frame_control & 0x03
            ptr = 2 
            
            if first_seg:
                total_length = data[ptr]
                ptr += 1
            else:
                logger.warning("[WISE-2410] Error: Ini bukan segmen pertama.")
                return SensorData(
                    device_id="", gateway_id="", rssi=0, snr=0, data1=None, 
                    data2="Frame Segment Error", device_name=config.device_name
                )

            if addr_mode == 0x01: 
                ptr += 2
            elif addr_mode == 0x02:
                ptr += 8
                
            wpayload_bytes = data[ptr : ptr + total_length]
            
            if len(wpayload_bytes) != total_length:
                msg = f"Data Corrupt: Header TotaLength={total_length}, found {len(wpayload_bytes)} bytes."
                logger.error(f"[WISE-2410] {msg}")
                return SensorData(
                    device_id="", gateway_id="", rssi=0, snr=0, data1=None, 
                    data2=msg, device_name=config.device_name
                )
            
            crc_byte_from_payload = data[ptr + total_length]
            calculated_crc = self._crc8_ccitt(wpayload_bytes)
            
            if version == 1:
                calculated_crc = (~calculated_crc) & 0xFF
            
            if calculated_crc != crc_byte_from_payload:
                msg = f"CRC Mismatch: Expected {crc_byte_from_payload:02x}, got {calculated_crc:02x}"
                logger.error(f"[WISE-2410] {msg}")
                return SensorData(
                    device_id="", gateway_id="", rssi=0, snr=0, data1=None, 
                    data2=msg, device_name=config.device_name
                )
            
            logger.info("[WISE-2410] CRC Check OK.")

            parsed_chunks = self._parse_wpayload(wpayload_bytes)
            logger.info(f"[WISE-2410] Parsed Chunks: {json.dumps(parsed_chunks, indent=2, default=str)}")
            
            vel_values = []
            avg_vel = 0.0
            data2_string = None 

            for chunk in parsed_chunks:
                if chunk.get("type", "").startswith("Accelerometer"):
                    axes_data = chunk.get("axes_data", {})
                    for axis, values in axes_data.items():
                        if "velocity_mm_s" in values:
                            vel_values.append(values["velocity_mm_s"])
            
            if vel_values:
                avg_vel = sum(vel_values) / len(vel_values)
                logger.info(f"[WISE-2410] Found Velocity values: {vel_values}. Average: {avg_vel}")
                
                data2_string = ",".join([str(v) for v in vel_values])
                
            else:
                logger.warning("[WISE-2410] No accelerometer Velocity data found in payload.")
                avg_vel = 0.0
            
            return SensorData(
                device_id="", 
                gateway_id="",
                rssi=0, 
                snr=0,  
                data1=avg_vel,       
                data2=data2_string,  
                relay1=None, 
                relay2=None,
                device_name=config.device_name
            )
        
        except IndexError as e:
            logger.error(f"[WISE-2410] Payload parsing error: {e}. Data too short: {hex_data}")
            return SensorData(
                device_id="", gateway_id="", rssi=0, snr=0, data1=None, 
                data2="Payload parsing error", device_name=config.device_name
            )
        except Exception as e:
            logger.error(f"[WISE-2410] Unexpected decode error: {e}")
            return SensorData(
                device_id="", gateway_id="", rssi=0, snr=0, data1=None, 
                data2=f"Unexpected error: {e}", device_name=config.device_name
            )
        

class PHSensorDecoder(SensorDecoder):
    """Decoder for PH sensors (SRP)"""
    
    def decode(self, hex_data: str, config: SensorConfig) -> SensorData:
        params = config.decoder_params
        
        # Extract PH and temperature
        temp_ph = ((int(hex_data[24:26], 16)) + (int(hex_data[22:24], 16) * 256)) / 100
        ph = ((int(hex_data[28:30], 16)) + (int(hex_data[26:28], 16) * 256)) / 100
        relay1, relay2 = self.extract_relay_data(hex_data)
        
        return SensorData(
            device_id="",
            gateway_id="",
            rssi=0,
            snr=0,
            data1=temp_ph,
            data2=ph,
            relay1=relay1,
            relay2=relay2,
            device_name=config.device_name
        )


class MilesightTHDecoder(SensorDecoder):
    """Decoder for Milesight Temperature/Humidity sensors"""
    
    def decode(self, payload_object: dict, config: SensorConfig) -> SensorData:
        # For Milesight sensors, we get JSON object instead of hex
        temperature = payload_object.get('temperature')
        humidity = payload_object.get('humidity')
        battery = payload_object.get('battery')
        
        return SensorData(
            device_id="",
            gateway_id="",
            rssi=0,
            snr=0,
            data1=temperature,
            data2=humidity,
            battery=battery,
            device_name=config.device_name
        )


class DatabaseHandler:
    """Handles PostgreSQL database operations"""
    
    def __init__(self):
        self.connection_params = {
            'host': postgres_host,
            'dbname': postgres_database,
            'user': postgres_user,
            'password': postgres_password,
            'port': '5432'
        }
    
    def get_connection(self):
        """Get database connection"""
        try:
            return psycopg2.connect(**self.connection_params)
        except Exception as e:
            logger.error(f"Database connection failed: {e}")
            raise
    
    def get_device_config(self, device_id: str) -> Optional[Dict[str, Any]]:
        """Get device configuration from database"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                query = "SELECT ba1, bb1, ba2, bb2, otomatis1, otomatis2 FROM device_list WHERE id_device = %s"
                cursor.execute(query, (device_id,))
                result = cursor.fetchone()
                
                if result:
                    return {
                        'ba1': float(result[0]),
                        'bb1': float(result[1]),
                        'ba2': float(result[2]) if result[2] is not None else None,
                        'bb2': float(result[3]) if result[3] is not None else None,
                        'otomatis1': int(result[4]),
                        'otomatis2': int(result[5]) if result[5] is not None else None
                    }
                return None
        except Exception as e:
            logger.error(f"Failed to get device config for {device_id}: {e}")
            return None
    
    def save_sensor_data(self, sensor_data: SensorData) -> bool:
        """Save sensor data to database"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                # Prepare SQL based on available data
                columns = ['device', 'gateway', 'rssi', 'snr']
                values = [sensor_data.device_id, sensor_data.gateway_id, sensor_data.rssi, sensor_data.snr]
                placeholders = ['%s', '%s', '%s', '%s']
                
                if sensor_data.data1 is not None:
                    columns.append('data1')
                    values.append(sensor_data.data1)
                    placeholders.append('%s')
                
                if sensor_data.data2 is not None:
                    columns.append('data2')
                    values.append(sensor_data.data2)
                    placeholders.append('%s')
                
                if sensor_data.data3 is not None:
                    columns.append('data3')
                    values.append(sensor_data.data3)
                    placeholders.append('%s')
                
                if sensor_data.data4 is not None:
                    columns.append('data4')
                    values.append(sensor_data.data4)
                    placeholders.append('%s')
                
                if sensor_data.relay1 is not None:
                    columns.append('relay1')
                    values.append(sensor_data.relay1)
                    placeholders.append('%s')
                
                if sensor_data.relay2 is not None:
                    columns.append('relay2')
                    values.append(sensor_data.relay2)
                    placeholders.append('%s')
                
                if sensor_data.battery is not None:
                    columns.append('battery')
                    values.append(sensor_data.battery)
                    placeholders.append('%s')
                
                if sensor_data.device_name:
                    columns.append('device_name')
                    values.append(sensor_data.device_name)
                    placeholders.append('%s')
                
                sql = f"INSERT INTO log_lorawan ({', '.join(columns)}) VALUES ({', '.join(placeholders)})"
                cursor.execute(sql, values)
                conn.commit()
                
                logger.info(f"Saved data for device {sensor_data.device_id}")
                return True
                
        except Exception as e:
            logger.error(f"Failed to save sensor data: {e}")
            return False


class ChirpStackDownlink:
    """Handles ChirpStack downlink operations"""
    
    def __init__(self):
        self.server_downlink = server_downlink
        self.api_token = api_token
    
    def send_downlink(self, device_eui: str, data: bytes, f_port: int = 1, confirmed: bool = False) -> bool:
        """Send downlink message to device"""
        try:
            channel = grpc.insecure_channel(self.server_downlink)
            client = api.DeviceServiceStub(channel)
            auth_token = [("authorization", f"Bearer {self.api_token}")]
            
            req = api.EnqueueDeviceQueueItemRequest()
            req.queue_item.confirmed = confirmed
            req.queue_item.data = data
            req.queue_item.dev_eui = device_eui
            req.queue_item.f_port = f_port
            
            resp = client.Enqueue(req, metadata=auth_token)
            logger.info(f"Downlink sent to {device_eui}, ID: {resp.id}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to send downlink to {device_eui}: {e}")
            return False
    
    def handle_alarm_logic(self, sensor_data: SensorData, device_config: Dict[str, Any]) -> None:
        """Handle alarm logic and send appropriate downlink commands"""
        if not device_config:
            return
        
        # Alarm 1 logic
        if device_config.get('otomatis1') == 1 and sensor_data.data1 is not None:
            ba1 = device_config['ba1']
            bb1 = device_config['bb1']
            
            if bb1 <= sensor_data.data1 < ba1:
                # Value in normal range
                if sensor_data.relay1 == "1":
                    # Turn off alarm
                    self.send_downlink(sensor_data.device_id, bytes([0x03, 0x00, 0x11]))
                    logger.info("Alarm 1 deactivated")
            else:
                # Value out of range
                if sensor_data.relay1 == "0":
                    # Turn on alarm
                    self.send_downlink(sensor_data.device_id, bytes([0x03, 0x01, 0x11]))
                    logger.info("Alarm 1 activated")
        
        # Alarm 2 logic (if applicable)
        if (device_config.get('otomatis2') == 1 and 
            sensor_data.data2 is not None and 
            device_config.get('ba2') is not None):
            
            ba2 = device_config['ba2']
            bb2 = device_config['bb2']
            
            if bb2 <= sensor_data.data2 < ba2:
                # Value in normal range
                if sensor_data.relay2 == "1":
                    # Turn off alarm
                    self.send_downlink(sensor_data.device_id, bytes([0x03, 0x11, 0x00]))
                    logger.info("Alarm 2 deactivated")
            else:
                # Value out of range
                if sensor_data.relay2 == "0":
                    # Turn on alarm
                    self.send_downlink(sensor_data.device_id, bytes([0x03, 0x11, 0x01]))
                    logger.info("Alarm 2 activated")


class LoRaWANDecoderManager:
    """Main decoder manager that handles sensor configuration and decoding"""
    
    def __init__(self):
        self.decoders = {
            'TH_LT22222L': TemperatureHumidityDecoder(),
            'LL_LT22222L': LiquidLevelDecoder(),
            'FM_LT22222L': FlowMeterDecoder(),
            'VB_SRP': VibrationDecoder(),
            'PH_SRP': PHSensorDecoder(),
            'TH_MS': MilesightTHDecoder(),
            'WISE-2410': VibrationWISE2410Decoder()
        }
        
        # Sensor configurations with parameters
        self.sensor_configs = {
            'TH LT-22222-L': SensorConfig(
                sensor_type='TH_LT22222L',
                device_pattern='TH LT-22222-L',
                decoder_params={
                    'temp_formula': {'a': 72.917, 'b': -66.875, 'offset': -2},
                    'humi_formula': {'a': 41.667, 'b': -12.5, 'offset': 7}
                },
                device_name='TH Seasoning Room'
            ),
            'LL LT-22222-L': SensorConfig(
                sensor_type='LL_LT22222L',
                device_pattern='LL LT-22222-L',
                decoder_params={
                    'calibration': {
                        'current_min': 4.00, 'current_max': 20.0,
                        'value_min': 0, 'value_max': 5000,
                        'linear_a': 1.00008, 'linear_b': -0.4015, 'offset': 130
                    }
                },
                device_name='LL Chiller'
            ),
            'FM LT-22222-L': SensorConfig(
                sensor_type='FM_LT22222L',
                device_pattern='FM LT-22222-L',
                decoder_params={
                    'flow_calculation': {
                        'current_min': 4.00, 'current_range': 16.0, 'flow_range': 14, 'offset': 0.0001
                    }
                },
                device_name='FM Factory'
            ),
            'VB SRP': SensorConfig(
                sensor_type='VB_SRP',
                device_pattern='VB SRP',
                decoder_params={
                    'hz_to_mms_factor': 40
                },
                device_name='Vibration Sensor'
            ),
            'PH SRP': SensorConfig(
                sensor_type='PH_SRP',
                device_pattern='PH SRP',
                decoder_params={},
                device_name='PH Sensor'
            ),
            'TH MS': SensorConfig(
                sensor_type='TH_MS',
                device_pattern='TH MS',
                decoder_params={},
                device_name='TH Milesight'
            ),
            'Vibration #1': SensorConfig(
                sensor_type='WISE-2410',
                device_pattern='Vibration #1',
                decoder_params={
                    'hz_to_mms_factor': 40
                },
                device_name='Vibration Sensor'
            )
        }
        
        self.db_handler = DatabaseHandler()
        self.downlink_handler = ChirpStackDownlink()
    
    def add_sensor_config(self, pattern: str, config: SensorConfig) -> None:
        """Add or update sensor configuration"""
        self.sensor_configs[pattern] = config
        logger.info(f"Added sensor config for pattern: {pattern}")
    
    def get_sensor_config(self, application_name: str) -> Optional[SensorConfig]:
        """Get sensor configuration based on application name"""
        for pattern, config in self.sensor_configs.items():
            if pattern in application_name:
                return config
        return None
    
    def decode_sensor_data(self, payload: dict) -> Optional[SensorData]:
        """Decode sensor data based on device type"""
        try:
            device_id = payload['deviceInfo']['devEui']
            gateway_id = payload['rxInfo'][0]['gatewayId']
            rssi = payload['rxInfo'][0]['rssi']
            snr = payload['rxInfo'][0]['snr']
            application_name = payload['deviceInfo']['deviceName']
            
            # Get sensor configuration
            config = self.get_sensor_config(application_name)
            if not config:
                logger.warning(f"No configuration found for device: {application_name}")
                return None
            
            # Get appropriate decoder
            decoder = self.decoders.get(config.sensor_type)
            if not decoder:
                logger.error(f"No decoder found for sensor type: {config.sensor_type}")
                return None
            
            # Decode based on sensor type
            if config.sensor_type == 'TH_MS':
                # Milesight sensors use JSON object
                sensor_data = decoder.decode(payload.get('object', {}), config)
            else:
                # Other sensors use hex data
                data = payload.get('data', '')
                print(data)
                if not data:
                    logger.warning(f"No data field in payload for device {device_id}")
                    return None
                
                binary_data = base64.b64decode(data)
                hex_data = binascii.hexlify(binary_data).decode()
                sensor_data = decoder.decode(hex_data, config)
            
            # Set common fields
            sensor_data.device_id = device_id
            sensor_data.gateway_id = gateway_id
            sensor_data.rssi = rssi
            sensor_data.snr = snr
            
            logger.info(f"Decoded data for {device_id}: {sensor_data}")
            return sensor_data
            
        except Exception as e:
            logger.error(f"Failed to decode sensor data: {e}")
            return None
    
    def process_message(self, payload: dict) -> bool:
        """Process complete MQTT message"""
        try:
            # Decode sensor data
            sensor_data = self.decode_sensor_data(payload)
            if not sensor_data:
                return False
            
            # Get device configuration for alarm logic
            device_config = self.db_handler.get_device_config(sensor_data.device_id)
            
            # Handle alarm logic
            if device_config:
                self.downlink_handler.handle_alarm_logic(sensor_data, device_config)
            
            # Save to database
            success = self.db_handler.save_sensor_data(sensor_data)
            
            return success
            
        except Exception as e:
            logger.error(f"Failed to process message: {e}")
            return False


# Global decoder manager instance
decoder_manager = LoRaWANDecoderManager()


def on_message(client, userdata, message):
    """MQTT message callback function"""
    current_datetime = datetime.now()
    payload_topic = message.topic
    
    try:
        if "/event/up" in payload_topic:
            global start_upnormaltime
            start_upnormaltime = datetime.now()
            
            # Parse JSON payload
            payload = json.loads(message.payload.decode())
            
            # Log basic message info
            device = payload['deviceInfo']['devEui']
            gateway = payload['rxInfo'][0]['gatewayId']
            rssi = payload['rxInfo'][0]['rssi']
            snr = payload['rxInfo'][0]['snr']
            count = payload['fCnt']
            application = payload['deviceInfo']['deviceName']
            
            logger.info(f"Device: {device} | Gateway: {gateway} | RSSI: {rssi} | SNR: {snr} | Count: {count}")
            
            # Process message using decoder manager
            success = decoder_manager.process_message(payload)
            
            if success:
                logger.info(f"Successfully processed message from {device}")
            else:
                logger.warning(f"Failed to process message from {device}")
        else:
            logger.debug(f"Ignoring non-uplink message: {payload_topic}")
            
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse JSON payload: {e}")
    except KeyError as e:
        logger.error(f"Missing required field in payload: {e}")
    except Exception as e:
        logger.error(f"Unexpected error processing message: {e}")


def main():
    """Main function to run the LoRaWAN decoder service"""
    global upnormal, start_printtime, start_upnormaltime
    
    logger.info("Starting LoRaWAN Decoder Service")
    
    while True:
        current_whiletime = datetime.now()
        
        if upnormal == 1:
            # Initialize MQTT client
            client = mqtt.Client()
            
            # Connect to MQTT broker
            mqttcon = 1
            while mqttcon == 1:
                try:
                    logger.info("Connecting to MQTT...")
                    client.connect(server, 1883)
                    mqttcon = 0
                except Exception as e:
                    logger.error(f"MQTT connection failed: {e}. Retrying in 5 seconds...")
                    time.sleep(5)
            
            # Subscribe to topics
            try:
                client.subscribe("application/9c96c9b6-0487-46c0-8c6f-44534cf28d3d/device/#")
                logger.info("Subscribed to LoRaWAN topics")
            except Exception as e:
                logger.error(f"Failed to subscribe to topics: {e}")
            
            # Set callback function
            client.on_message = on_message
            upnormal = 0
        else:
            client.loop_start()
            
            # Print status every minute
            if current_whiletime - start_printtime >= timer_print:
                logger.info(f"Service running: {current_whiletime.strftime('%Y-%m-%d %H:%M:%S')}")
                start_printtime = datetime.now()
        
        # Restart connection every 5 minutes
        if current_whiletime - start_upnormaltime >= timer_upnormal:
            upnormal = 1
            start_upnormaltime = datetime.now()
            logger.info("Restarting MQTT connection")


if __name__ == "__main__":
    main()

