//! 日期时间解码（通达信 TCP 两种格式：分钟级 zipday / 日线级 YYYYMMDD）。

/// 按K线周期解析4字节时间，返回 (year, month, day, hour, minute, new_pos)。
///
/// 分钟级（category<4 或 ==7/8）：2字节压缩日期+2字节分钟数，year=(>>11)+2004；
/// 日线及以上：4字节 YYYYMMDD，hour=15, minute=0（收盘时间）。
pub fn get_datetime(
    category: i64,
    data: &[u8],
    pos: usize,
) -> Result<(i64, i64, i64, i64, i64, usize), String> {
    let take4 = |p: usize| -> Result<[u8; 4], String> {
        data.get(p..p + 4)
            .map(|s| s.try_into().unwrap())
            .ok_or_else(|| format!("datetime 截断 @{p}"))
    };
    if category < 4 || category == 7 || category == 8 {
        let b = take4(pos)?;
        let zipday = u16::from_le_bytes([b[0], b[1]]) as i64;
        let tminutes = u16::from_le_bytes([b[2], b[3]]) as i64;
        let year = (zipday >> 11) + 2004;
        let month = (zipday % 2048) / 100;
        let day = (zipday % 2048) % 100;
        let hour = tminutes / 60;
        let minute = tminutes % 60;
        return Ok((year, month, day, hour, minute, pos + 4));
    }
    let b = take4(pos)?;
    let zipday = u32::from_le_bytes(b) as i64;
    Ok((
        zipday / 10000,
        (zipday % 10000) / 100,
        zipday % 100,
        15,
        0,
        pos + 4,
    ))
}

/// 解析2字节时间（分钟数），返回 (hour, minute, new_pos)。
pub fn get_time(data: &[u8], pos: usize) -> Result<(i64, i64, usize), String> {
    let b = data
        .get(pos..pos + 2)
        .ok_or_else(|| format!("trade time 截断 @{pos}"))?;
    let tminutes = u16::from_le_bytes([b[0], b[1]]) as i64;
    Ok((tminutes / 60, tminutes % 60, pos + 2))
}
