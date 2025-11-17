import base64
import struct
import json
from datetime import datetime

def crc8_ccitt(data, init=0xFF, poly=0x07):
    """
    Menghitung CRC-8-CCITT (Poly: x^8 + x^2 + x + 1, Init: 0xFF)
    Sesuai dokumen.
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

def parse_temperature(data):
    """
    Parses Sensor Data -> Temperature (Range: 0x0)
    Menggunakan struktur ver.01
    """
    parsed = {"type": "Temperature"}
    
    # CH Index / Mask
    ch_mask = data[0]
    parsed["channel"] = (ch_mask >> 5) & 0x07
    mask = ch_mask & 0x1F
    
    ptr = 1 # Pointer setelah byte ch_mask
    
    if mask & 0x01: # Bit 0: Sensor Status
        status = data[ptr]
        parsed["status"] = {
            "sensor_fail": bool(status & 0x01)
        }
        ptr += 1
        
    if mask & 0x02: # Bit 1: Sensor Event
        event = struct.unpack('<H', data[ptr:ptr+2])[0]
        parsed["event"] = {
            "high_alarm": bool(event & 0x01),
            "low_alarm": bool(event & 0x02)
        }
        ptr += 2
        
    if mask & 0x04: # Bit 2: Sensor Value
        # Asumsi unit 0.001 °C dari downlink cmd
        raw_val = struct.unpack('<i', data[ptr:ptr+4])[0] 
        parsed["value_celsius"] = raw_val * 0.001
        ptr += 4

    if mask & 0x08: # Bit 3: Sensor Max Value
        raw_val = struct.unpack('<i', data[ptr:ptr+4])[0]
        parsed["max_value_celsius"] = raw_val * 0.001
        ptr += 4

    if mask & 0x10: # Bit 4: Sensor Min Value
        raw_val = struct.unpack('<i', data[ptr:ptr+4])[0]
        parsed["min_value_celsius"] = raw_val * 0.001
        ptr += 4
        
    return parsed

def parse_accelerometer(data, sensor_range):
    """
    Parses Sensor Data -> Accelerometer (Range: 0x4, 0x5)
    Menggunakan struktur ver.01
    """
    unit_g_or_ms2 = "g" if sensor_range == 0x4 else "m/s^2"
    
    parsed = {
        "type": f"Accelerometer ({unit_g_or_ms2})",
        "axes_data": {}
    }
    
    # Axis Mask / Mask
    axis_mask_byte = data[0]
    mask = axis_mask_byte & 0x1F
    
    axes = []
    if axis_mask_byte & 0x80: axes.append("X") # Bit 0
    if axis_mask_byte & 0x40: axes.append("Y") # Bit 1
    if axis_mask_byte & 0x20: axes.append("Z") # Bit 2
    parsed["axes_present"] = axes
    
    ptr = 1 # Pointer setelah byte axis_mask

    # Cek Mask bit 0 untuk menentukan Extend Mask A atau B
    if not (mask & 0x01): # Format Mask A
        extend_mask_a = data[ptr]
        ptr += 1
        
        has_event = bool(mask & 0x02)
        has_vel = bool(extend_mask_a & 0x01)
        has_peak_ac = bool(extend_mask_a & 0x02)
        has_rms_ac = bool(extend_mask_a & 0x04)
        
        # Unit Peak/RMS berbeda untuk Range 4 dan 5
        peak_rms_unit = 0.001 if sensor_range == 0x4 else 0.01
        peak_rms_unit_str = "g" if sensor_range == 0x4 else "m/s^2"
        
        for axis in axes:
            axis_data = {}
            if has_event:
                event = struct.unpack('<H', data[ptr:ptr+2])[0]
                axis_data["event"] = {
                    "high_alarm_rms": bool(event & 0x01),
                    "sensor_error": bool(event & 0x02)
                }
                ptr += 2
            if has_vel:
                # OA Value of Vibration Velocity (0.01 mm/sec)
                raw_val = struct.unpack('<H', data[ptr:ptr+2])[0]
                axis_data["velocity_mm_s"] = raw_val * 0.01
                ptr += 2
            if has_peak_ac:
                # Peak Value of Acceleration
                raw_val = struct.unpack('<H', data[ptr:ptr+2])[0]
                axis_data[f"peak_ac_{peak_rms_unit_str}"] = raw_val * peak_rms_unit
                ptr += 2
            if has_rms_ac:
                # RMS of Acceleration
                raw_val = struct.unpack('<H', data[ptr:ptr+2])[0]
                axis_data[f"rms_ac_{peak_rms_unit_str}"] = raw_val * peak_rms_unit
                ptr += 2
            parsed["axes_data"][axis] = axis_data
            
        # Parse Mask2, Log Index, Time (fitur ver.01)
        mask2 = data[ptr]
        ptr += 1
        
        if mask2 & 0x01: # Bit 0: Index number
            parsed["log_index"] = struct.unpack('<I', data[ptr:ptr+4])[0]
            ptr += 4
        if mask2 & 0x02: # Bit 1: Time
            ts = struct.unpack('<I', data[ptr:ptr+4])[0]
            parsed["measurement_time_utc"] = datetime.utcfromtimestamp(ts).isoformat() + "Z"
            ptr += 4
            
    else: # Format Mask B (Massive Data)
        parsed["data"] = "Massive Data Payload (Mask B) - Parsing tidak diimplementasikan"
        # Parsing bisa ditambahkan di sini mengikuti
        pass

    return parsed

def parse_device_data(data):
    """
    Parses Device Data (I/O Type: 0x6)
    Menggunakan struktur ver.01
    """
    parsed = {"type": "Device Data"}
    
    # Mask
    mask = data[0]
    
    ptr = 1 # Pointer setelah byte mask
    
    if mask & 0x01: # Bit 0: Device event
        event = data[ptr]
        parsed["event"] = {
            "battery_low": bool(event & 0x01)
        }
        ptr += 1
        
    if mask & 0x02: # Bit 1: Power source
        source = data[ptr]
        parsed["power_source"] = {
            "power_line": bool(source & 0x01),
            "battery": bool(source & 0x02)
        }
        ptr += 1
        
    if mask & 0x08: # Bit 3: Battery voltage
        # Asumsi unit 0.001 V (mV) berdasarkan (range 0-65.535V)
        raw_val = struct.unpack('<H', data[ptr:ptr+2])[0]
        parsed["battery_voltage_V"] = raw_val * 0.001
        ptr += 2
        
    if mask & 0x10: # Bit 4: Timestamp
        ts = struct.unpack('<I', data[ptr:ptr+4])[0]
        parsed["timestamp_utc"] = datetime.utcfromtimestamp(ts).isoformat() + "Z"
        ptr += 4
        
    return parsed

def parse_wpayload(payload_bytes):
    """
    Parses the WISE LPWAN Payload (WPayload)
    """
    ptr = 0
    parsed_chunks = []
    
    while ptr < len(payload_bytes):
        # I/O Type dan Sensor Range
        type_range_byte = payload_bytes[ptr]
        io_type = (type_range_byte >> 4) & 0x0F
        
        # Semua format ver.01 memiliki Len byte di posisi kedua
        length = payload_bytes[ptr + 1]
        
        # Data aktual (setelah Type/Range dan Len)
        data_chunk = payload_bytes[ptr + 2 : ptr + 2 + length]
        
        if io_type == 0x5: # Sensor data
            sensor_range = type_range_byte & 0x0F
            if sensor_range == 0x0: # Temperature
                parsed_data = parse_temperature(data_chunk)
            elif sensor_range in [0x4, 0x5]: # Accelerometer
                parsed_data = parse_accelerometer(data_chunk, sensor_range)
            else:
                parsed_data = {"type": "Unknown Sensor", "range": sensor_range}
            parsed_chunks.append(parsed_data)
            
        elif io_type == 0x6: # Device data
            parsed_data = parse_device_data(data_chunk)
            parsed_chunks.append(parsed_data)
            
        else:
            # Tipe data lain (DI, AI, dll.) tidak ada di payload Anda
            parsed_chunks.append({"type": f"Unknown I/O Type {io_type}"})

        # Pindah pointer ke chunk berikutnya
        # 1 (Type/Range) + 1 (Len) + length (data)
        ptr += (2 + length)
        
    return parsed_chunks

def decode_payload(payload_b64):
    """
    Fungsi utama untuk men-decode seluruh frame payload
    """
    try:
        # 1. Decode Base64
        data = base64.b64decode(payload_b64)
    except Exception as e:
        print(f"Error decoding Base64: {e}")
        return

    print(f"--- Menganalisis {len(data)} bytes data ---")
    print(f"Hex: {data.hex()}")
    print("---")

    # 2. Parse WHDR (Header)
    frame_control = data[0]
    seq_num = data[1]
    
    # Frame Control Bits
    first_seg = (frame_control >> 7) & 0x01
    addr_mode = (frame_control >> 2) & 0x03
    version = frame_control & 0x03
    
    whdr = {
        "frame_control": f"0x{frame_control:02x}",
        "is_first_segment": bool(first_seg),
        "address_mode": addr_mode,
        "frame_version": version,
        "sequence_number": seq_num
    }
    
    ptr = 2 # Pointer setelah Frame Control dan Seq Num
    
    if first_seg:
        total_length = data[ptr]
        whdr["total_length"] = total_length
        ptr += 1
    else:
        print("Error: Ini bukan segmen pertama, parsing mungkin tidak lengkap.")
        return

    if addr_mode == 0x01: 
        whdr["source_address"] = data[ptr:ptr+2].hex()
        ptr += 2
    elif addr_mode == 0x02:
        whdr["source_address"] = data[ptr:ptr+8].hex()
        ptr += 8
        
    print("1. WHDR (Header) Parsed:")
    print(json.dumps(whdr, indent=2))
    print("---")
    
    payload_len = whdr.get("total_length", 0)
    if payload_len == 0:
        print("Error: Total Length tidak ditemukan di header.")
        return
        
    wpayload_bytes = data[ptr : ptr + payload_len]
    if len(wpayload_bytes) != payload_len:
        print(f"Error: Data korup. Header TotaLength={payload_len}, tapi hanya {len(wpayload_bytes)} bytes tersisa.")
        return

    crc_byte_from_payload = data[ptr + payload_len]
    
    calculated_crc = crc8_ccitt(wpayload_bytes)
    
    if version == 1:
        calculated_crc = (~calculated_crc) & 0xFF
        
    crc_check = {
        "expected_crc": f"0x{crc_byte_from_payload:02x}",
        "calculated_crc": f"0x{calculated_crc:02x}",
        "is_valid": calculated_crc == crc_byte_from_payload
    }
    
    print("2. WCRC (CRC) Check:")
    print(json.dumps(crc_check, indent=2))
    print("---")

    if crc_check["is_valid"]:
        print("3. WPayload (Data) Parsed:")
        parsed_payload = parse_wpayload(wpayload_bytes)
        print(json.dumps(parsed_payload, indent=2, default=str))
    else:
        print("CRC tidak valid! Parsing WPayload dibatalkan.")


payload_string = "gbw6UAgHAAAAcX8AAFUj4gcAAAUABQAEAAAABQAFAAQAAAAGAAUABAADAAAAAOYIilxgCRsAAr0O5giKXKA="
decode_payload(payload_string)