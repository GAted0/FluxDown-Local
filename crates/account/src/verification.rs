//! 配对 / 配对码面板共用的秒级计时器。

use std::time::Duration;

use gpui::{Context, Window};

/// 每秒回调 `tick`（返回 `false` 结束）；视图销毁时自动停止。
/// 调用方用「代际」自行作废被新一轮验证码取代的旧计时器。
pub(crate) fn spawn_ticker<V: 'static>(
    window: &mut Window,
    cx: &mut Context<V>,
    tick: impl Fn(&mut V, &mut Window, &mut Context<V>) -> bool + 'static,
) {
    cx.spawn_in(window, async move |this, cx| {
        loop {
            cx.background_executor().timer(Duration::from_secs(1)).await;
            match this.update_in(cx, |this, window, cx| tick(this, window, cx)) {
                Ok(true) => {}
                Ok(false) | Err(_) => break,
            }
        }
    })
    .detach();
}
