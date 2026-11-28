//! 标准通道扩展：F10 公司信息（0x109B/0x109C）、板块文件（0x1869/0x186A）、
//! 报告/财务文件分块（0x06B9）。

use crate::cursor::{decode_gbk, Cursor};
use crate::types::{BlockInfo, CompanyInfoCategory};

fn gbk_pad(name: &str, n: usize) -> Vec<u8> {
    let (enc, _, _) = encoding_rs::GBK.encode(name);
    let mut v = enc.into_owned();
    v.truncate(n);
    v.resize(n, 0);
    v
}

fn std_req(head: &[u8], payload: &[u8]) -> Vec<u8> {
    let mut buf = Vec::from(head);
    buf.extend_from_slice(payload);
    buf
}

/// F10 目录请求（0x109B）。
pub fn build_f10_category_request(market: u16, code: &str) -> Vec<u8> {
    let mut payload = Vec::new();
    payload.extend_from_slice(&market.to_le_bytes());
    payload.extend_from_slice(&crate::transaction::pad6(code));
    payload.extend_from_slice(&0u32.to_le_bytes());
    std_req(
        &[
            0x0c, 0x0f, 0x10, 0x9b, 0x00, 0x01, 0x0e, 0x00, 0x0e, 0x00, 0xcf, 0x02,
        ],
        &payload,
    )
}

/// 解析 F10 目录（152B/条：`<64s80sII`）。
pub fn parse_f10_category(body: &[u8]) -> Result<Vec<CompanyInfoCategory>, String> {
    let mut cur = Cursor::new(body);
    let num = cur.u16()? as usize;
    let mut out = Vec::with_capacity(num);
    for _ in 0..num {
        let name_b = cur.bytes(64)?;
        let filename_b = cur.bytes(80)?;
        let start = cur.u32()? as i64;
        let length = cur.u32()? as i64;
        out.push(CompanyInfoCategory {
            name: decode_gbk(name_b),
            filename: decode_gbk(filename_b),
            start,
            length,
        });
    }
    Ok(out)
}

/// F10 正文请求（0x109C）。
pub fn build_f10_content_request(
    market: u16,
    code: &str,
    filename: &str,
    offset: u32,
    length: u32,
) -> Vec<u8> {
    let mut payload = Vec::new();
    payload.extend_from_slice(&market.to_le_bytes());
    payload.extend_from_slice(&crate::transaction::pad6(code));
    payload.extend_from_slice(&0u16.to_le_bytes());
    payload.extend_from_slice(&gbk_pad(filename, 80));
    payload.extend_from_slice(&offset.to_le_bytes());
    payload.extend_from_slice(&length.to_le_bytes());
    payload.extend_from_slice(&0u32.to_le_bytes());
    std_req(
        &[
            0x0c, 0x07, 0x10, 0x9c, 0x00, 0x01, 0x68, 0x00, 0x68, 0x00, 0xd0, 0x02,
        ],
        &payload,
    )
}

/// 解析 F10 正文（12B 头 + GBK 文本）。越界时按 Python 切片语义静默截断。
pub fn parse_f10_content(body: &[u8]) -> Result<String, String> {
    let mut cur = Cursor::new(body);
    cur.pos = 10;
    let length = cur.u16()? as usize;
    let end = (12 + length).min(body.len());
    let start = 12.min(body.len());
    let text = &body[start..end];
    Ok(decode_gbk_lossy(text))
}

fn decode_gbk_lossy(bytes: &[u8]) -> String {
    let (s, _, _) = encoding_rs::GBK.decode(bytes);
    s.into_owned()
}

/// 板块文件元信息请求（0x1869，40B 文件名）。
pub fn build_block_meta_request(filename: &str) -> Vec<u8> {
    std_req(
        &[
            0x0c, 0x39, 0x18, 0x69, 0x00, 0x01, 0x2a, 0x00, 0x2a, 0x00, 0xc5, 0x02,
        ],
        &ascii_pad(filename, 40),
    )
}

/// 解析板块元信息（`<I1s32s1s`）。
pub fn parse_block_meta(body: &[u8], filename: &str) -> Result<BlockInfo, String> {
    let mut cur = Cursor::new(body);
    let size = cur.u32()? as i64;
    let _v1 = cur.bytes(1)?;
    let md5_b = cur.bytes(32)?;
    Ok(BlockInfo {
        size,
        md5: String::from_utf8_lossy(md5_b).into_owned(), // Python 不 rstrip
        filename: filename.to_string(),
    })
}

fn ascii_pad(name: &str, n: usize) -> Vec<u8> {
    let mut v = name.as_bytes().to_vec();
    v.truncate(n);
    v.resize(n, 0);
    v
}

/// ASCII 解码并剥除尾部 \0（FileMeta.md5 用；BlockInfo.md5 不剥，直接 lossy）。
pub fn decode_ascii_trim(bytes: &[u8]) -> String {
    String::from_utf8_lossy(bytes)
        .trim_end_matches('\0')
        .to_string()
}

/// 板块文件 / 报告文件分块请求（0x186A / 0x06B9，同帧）。
pub fn build_file_block_request(filename: &str, start: u32, length: u32) -> Vec<u8> {
    let mut payload = Vec::new();
    payload.extend_from_slice(&start.to_le_bytes());
    payload.extend_from_slice(&length.to_le_bytes());
    payload.extend_from_slice(&ascii_pad(filename, 100));
    std_req(
        &[
            0x0c, 0x37, 0x18, 0x6a, 0x00, 0x01, 0x6e, 0x00, 0x6e, 0x00, 0xb9, 0x06,
        ],
        &payload,
    )
}

/// 解析文件块（跳过前 4 字节，返回原始二进制）。
pub fn parse_file_block(body: &[u8]) -> Result<Vec<u8>, String> {
    Ok(body.get(4..).unwrap_or_default().to_vec())
}
