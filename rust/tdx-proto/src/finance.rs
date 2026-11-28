//! 财务快照 0x0010（35 字段）与除权除息 0x000F。

use crate::cursor::{decode_utf8, Cursor};
use crate::datetime::get_datetime;
use crate::primitives::decode_volume;
use crate::transaction::pad6;
use crate::types::{FinanceRecord, XdxrRecord};

const SCALE: f64 = 10000.0; // 单位：万元/万股

fn std_head(tail: &[u8], market: u8, code: &str) -> Vec<u8> {
    // 14B 固定头（finance/xdxr 仅 method 尾两字节不同）+ `<B6s`
    let mut buf = Vec::from(tail);
    buf.push(market);
    buf.extend_from_slice(&pad6(code));
    buf
}

/// 财务快照请求（0x1F1876 / method 0x0010）。
pub fn build_finance_request(market: u8, code: &str) -> Vec<u8> {
    std_head(
        &[
            0x0c, 0x1f, 0x18, 0x76, 0x00, 0x01, 0x0b, 0x00, 0x0b, 0x00, 0x10, 0x00, 0x01, 0x00,
        ],
        market,
        code,
    )
}

pub fn parse_finance(
    body: &[u8],
    market: i64,
    code: &str,
) -> Result<Option<FinanceRecord>, String> {
    let mut cur = Cursor::new(body);
    cur.pos = 2;
    let market_b = cur.u8()? as i64;
    let code_b = decode_utf8(cur.bytes(6)?);
    if cur.remaining() < 136 {
        return Ok(None);
    }
    let liutong_guben = cur.f32()? as f64;
    let province = cur.u16()? as i64;
    let industry = cur.u16()? as i64;
    let updated_date = cur.u32()? as i64;
    let ipo_date = cur.u32()? as i64;
    let mut f = [0f64; 30];
    for slot in f.iter_mut() {
        *slot = cur.f32()? as f64;
    }
    let _ = (market, code);
    Ok(Some(FinanceRecord {
        market: market_b,
        code: code_b,
        liutong_guben: liutong_guben * SCALE,
        zong_guben: f[0] * SCALE,
        guojia_gu: f[1] * SCALE,
        faqiren_faren_gu: f[2] * SCALE,
        faren_gu: f[3] * SCALE,
        b_gu: f[4] * SCALE,
        h_gu: f[5] * SCALE,
        zhigong_gu: f[6] * SCALE,
        province,
        industry,
        updated_date,
        ipo_date,
        gudong_renshu: f[11],
        zong_zichan: f[7] * SCALE,
        liudong_zichan: f[8] * SCALE,
        guding_zichan: f[9] * SCALE,
        wuxing_zichan: f[10] * SCALE,
        liudong_fuzhai: f[12] * SCALE,
        changqi_fuzhai: f[13] * SCALE,
        ziben_gongjijin: f[14] * SCALE,
        jing_zichan: f[15] * SCALE,
        zhuying_shouru: f[16] * SCALE,
        zhuying_lirun: f[17] * SCALE,
        yingshou_zhangkuan: f[18] * SCALE,
        yingye_lirun: f[19] * SCALE,
        touzi_shouyu: f[20] * SCALE,
        jingying_xianjinliu: f[21] * SCALE,
        zong_xianjinliu: f[22] * SCALE,
        cunhuo: f[23] * SCALE,
        lirun_zonghe: f[24] * SCALE,
        shuihou_lirun: f[25] * SCALE,
        jing_lirun: f[26] * SCALE,
        weifen_lirun: f[27] * SCALE,
        meigujing_zichan: f[28],
        reserve2: f[29],
        symbol: String::new(),
    }))
}

/// 除权除息请求（0x1F1876 / method 0x000F）。
pub fn build_xdxr_request(market: u8, code: &str) -> Vec<u8> {
    std_head(
        &[
            0x0c, 0x1f, 0x18, 0x76, 0x00, 0x01, 0x0b, 0x00, 0x0b, 0x00, 0x0f, 0x00, 0x01, 0x00,
        ],
        market,
        code,
    )
}

fn category_name(category: i64) -> String {
    let s = match category {
        1 => "除权除息",
        2 => "送配股上市",
        3 => "非流通股上市",
        4 => "未知股本变动",
        5 => "股本变化",
        6 => "增发新股",
        7 => "股份回购",
        8 => "增发新股上市",
        9 => "转配股上市",
        10 => "可转债上市",
        11 => "扩缩股",
        12 => "非流通股缩股",
        13 => "送认购权证",
        14 => "送认沽权证",
        _ => "",
    };
    if s.is_empty() {
        category.to_string()
    } else {
        s.to_string()
    }
}

pub fn parse_xdxr(body: &[u8]) -> Result<Vec<XdxrRecord>, String> {
    if body.len() < 11 {
        return Err("xdxr body 过短".into());
    }
    let mut cur = Cursor::new(body);
    cur.pos = 9;
    let num = cur.u16()? as usize;
    let mut out = Vec::with_capacity(num);
    for _ in 0..num {
        let market_b = cur.u8()? as i64;
        let code_b = decode_utf8(cur.bytes(6)?);
        cur.skip(1)?; // padding
        let (year, month, day, _, _, npos) = get_datetime(9, body, cur.pos)?;
        cur.pos = npos;
        let category = cur.u8()? as i64;
        let chunk = cur.bytes(16)?;

        let mut rec = XdxrRecord {
            market: market_b,
            code: code_b,
            year,
            month,
            day,
            category,
            name: category_name(category),
            ..Default::default()
        };
        if category == 1 {
            let mut c = Cursor::new(chunk);
            let fenhong = c.f32()? as f64;
            let peigujia = c.f32()? as f64;
            let songzhuangu = c.f32()? as f64;
            let peigu = c.f32()? as f64;
            rec.fenhong = fenhong / 10.0;
            rec.peigujia = peigujia;
            rec.songzhuangu = songzhuangu / 10.0;
            rec.peigu = peigu / 10.0;
        } else if category == 11 || category == 12 {
            let mut c = Cursor::new(chunk);
            let _ = c.u32()?;
            let _ = c.u32()?;
            rec.suogu = c.f32()? as f64;
        } else if category == 13 || category == 14 {
            let mut c = Cursor::new(chunk);
            rec.xingquanjia = c.f32()? as f64;
            let _ = c.u32()?;
            rec.fenshu = c.u32()? as f64;
        } else {
            let mut c = Cursor::new(chunk);
            rec.panqian_liutong = decode_volume(c.u32()?);
            rec.qian_zongguben = decode_volume(c.u32()?);
            rec.panhou_liutong = decode_volume(c.u32()?);
            rec.hou_zongguben = decode_volume(c.u32()?);
        }
        out.push(rec);
    }
    Ok(out)
}
