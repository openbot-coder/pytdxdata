//! 三通道请求帧构造 + 响应帧头解析 + zlib 按需解压。
//!
//! - 标准通道（7709）：12B 头 `<HIHHHH` + payload（多数命令自带帧头常量）
//! - MAC 通道（7709）：10B 头 `<BIBHH`（head_flag=0x1C）+ 2B msg_id + body
//! - EX 通道（7727）：`<BIBHHH`（head_flag=0x01）+ 2B cmd + body
//! - 响应：16B 头 `<IIIHH`（magic/seq/method/zipsize/unzipsize）三通道共用

use std::io::Read;

pub const HEADER_SIZE: usize = 16;
pub const RESPONSE_MAGIC: u32 = 0x0074_CBB1; // 7654321

#[derive(Debug, Clone, Copy)]
pub struct FrameHeader {
    pub magic: u32,
    pub seq_id: u32,
    pub method: u32,
    pub zipsize: u32,
    pub unzipsize: u32,
}

/// 解析 16 字节响应帧头。
pub fn parse_header(buf: &[u8]) -> Result<FrameHeader, String> {
    if buf.len() < HEADER_SIZE {
        return Err(format!("帧头过短: {}B", buf.len()));
    }
    Ok(FrameHeader {
        magic: u32::from_le_bytes(buf[0..4].try_into().unwrap()),
        seq_id: u32::from_le_bytes(buf[4..8].try_into().unwrap()),
        method: u32::from_le_bytes(buf[8..12].try_into().unwrap()),
        // `<IIIHH`：zipsize/unzipsize 是 u16（M1 离线回放不走帧头，此处曾被误写成 u32 而 panic）。
        zipsize: u16::from_le_bytes(buf[12..14].try_into().unwrap()) as u32,
        unzipsize: u16::from_le_bytes(buf[14..16].try_into().unwrap()) as u32,
    })
}

/// 按需 zlib 解压 body（zipsize==unzipsize 直接返回）。
pub fn decompress_body(header: &FrameHeader, raw_body: &[u8]) -> Result<Vec<u8>, String> {
    if raw_body.len() != header.zipsize as usize {
        return Err(format!(
            "frame body 长度不符: header={}, actual={}",
            header.zipsize,
            raw_body.len()
        ));
    }
    if header.zipsize == header.unzipsize {
        return Ok(raw_body.to_vec());
    }
    let mut out = Vec::new();
    flate2::read::ZlibDecoder::new(raw_body)
        .read_to_end(&mut out)
        .map_err(|e| format!("zlib 解压失败: {e}"))?;
    if out.len() != header.unzipsize as usize {
        return Err(format!(
            "解压长度不符: header={}, actual={}",
            header.unzipsize,
            out.len()
        ));
    }
    Ok(out)
}

/// 标准通道请求帧：12B 头 `<HIHHHH` + payload。
pub fn std_request(cmd_id: u16, seq_id: u32, method: u16, payload: &[u8]) -> Vec<u8> {
    let total = (12 + payload.len()) as u16;
    let mut buf = Vec::with_capacity(total as usize);
    buf.extend_from_slice(&cmd_id.to_le_bytes());
    buf.extend_from_slice(&seq_id.to_le_bytes());
    buf.extend_from_slice(&total.to_le_bytes());
    buf.extend_from_slice(&total.to_le_bytes());
    buf.extend_from_slice(&method.to_le_bytes());
    buf.extend_from_slice(&0u16.to_le_bytes());
    buf.extend_from_slice(payload);
    buf
}

/// MAC 协议请求帧：10B 头 `<BIBHH`（flag, customize, version=B, zipsize, unzipsize）
/// + 2B msg_id + body（请求不压缩）。
pub fn mac_request(msg_id: u16, body: &[u8], head_flag: u8) -> Vec<u8> {
    let inner_len = (2 + body.len()) as u16;
    let mut buf = Vec::with_capacity(12 + body.len());
    buf.push(head_flag);
    buf.extend_from_slice(&0u32.to_le_bytes()); // customize
    buf.push(1u8); // version（1 字节）
    buf.extend_from_slice(&inner_len.to_le_bytes()); // zipsize
    buf.extend_from_slice(&inner_len.to_le_bytes()); // unzipsize
    buf.extend_from_slice(&msg_id.to_le_bytes());
    buf.extend_from_slice(body);
    buf
}

pub const MAC_HEAD_FLAG: u8 = 0x1C;
pub const EX_HEAD_FLAG: u8 = 0x01;

/// EX 类命令帧：`<BIBHHH` = 01 + 4B customize + 01(B) + zipsize + unzipsize + cmd(LE) + body。
pub fn ex_frame(cmd_id: u16, body: &[u8]) -> Vec<u8> {
    let inner_len = (2 + body.len()) as u16;
    let mut buf = Vec::with_capacity(12 + body.len());
    buf.push(EX_HEAD_FLAG);
    buf.extend_from_slice(&0u32.to_le_bytes());
    buf.push(1u8); // version（1 字节）
    buf.extend_from_slice(&inner_len.to_le_bytes());
    buf.extend_from_slice(&inner_len.to_le_bytes());
    buf.extend_from_slice(&cmd_id.to_le_bytes());
    buf.extend_from_slice(body);
    buf
}

/// EX 通道上的帧首字节改写（0x1C → 0x01），与 `ExTdxConnection.execute` 同规则。
pub fn ex_rewrite(mut request: Vec<u8>) -> Vec<u8> {
    if !request.is_empty() && request[0] == MAC_HEAD_FLAG {
        request[0] = EX_HEAD_FLAG;
    }
    request
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_header_zipsize_is_u16() {
        // <IIIHH：magic/seq/method/zipsize/unzipsize，后两字段各 2 字节。
        let mut buf = vec![0u8; HEADER_SIZE];
        buf[0..4].copy_from_slice(&RESPONSE_MAGIC.to_le_bytes());
        buf[4..8].copy_from_slice(&7u32.to_le_bytes());
        buf[8..12].copy_from_slice(&0x053Eu32.to_le_bytes());
        buf[12..14].copy_from_slice(&60000u16.to_le_bytes());
        buf[14..16].copy_from_slice(&60001u16.to_le_bytes());
        let h = parse_header(&buf).unwrap();
        assert_eq!(h.magic, RESPONSE_MAGIC);
        assert_eq!(h.seq_id, 7);
        assert_eq!(h.method, 0x053E);
        assert_eq!(h.zipsize, 60000); // 误写成 u32 会 panic 或读到越界内存
        assert_eq!(h.unzipsize, 60001);
    }
}
