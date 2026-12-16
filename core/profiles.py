"""D455 family modes from the March 2026 D400 datasheet, pages 75, 78-81.

Intersect these tables with SDK metadata. Enumeration does not prove that a
stream will run on a particular host, cable or shared USB controller.
"""

COLOR_USB3 = {
    (1280, 800): (5, 15, 30),
    (848, 480): (5, 15, 30, 60),
    (640, 480): (5, 15, 30, 60),
    (640, 360): (5, 15, 30, 60, 90),
    (480, 270): (5, 15, 30, 60, 90),
    (424, 240): (5, 15, 30, 60, 90),
}
DEPTH_USB3 = {
    (1280, 720): (5, 15, 30),
    **{size: (5, 15, 30, 60, 90) for size in
       ((848, 480), (640, 480), (640, 360), (480, 270), (424, 240))},
}
COLOR_USB2 = {
    (1280, 800): (15,), (1280, 720): (5, 10, 15),
    (640, 480): (5, 15, 30), (424, 240): (5, 15, 30, 60),
}
DEPTH_USB2 = {
    (1280, 720): (5,), (848, 480): (5, 10), (640, 480): (5, 15, 30),
    (640, 360): (30,), (480, 270): (5, 15, 30, 60),
}
# Table 4-11 gives these explicit simultaneous RGB/depth examples, with IR
# also enabled. The third example omits depth FPS, so it is not inferred here.
USB2_PAIRS = {
    ((640, 480, 30), (640, 480, 15)),
    ((424, 240, 30), (480, 270, 60)),
}
DEFAULT_PROFILE = (640, 480, "bgr8", 30, 640, 480, 30)


def available_profiles(device: dict) -> list:
    """Return documented, SDK-advertised RGB-D tuples without opening streams.

    USB 3 supports all table combinations (table 4-6). USB 2 deliberately
    exposes only explicit simultaneous examples rather than a Cartesian product.
    BGR8 and RGB8 are SDK conversions of the documented YUY2 color stream.
    """
    model = str(device.get("name", "")).upper().split()
    if not model or model[-1] not in {"D455F", "D455", "D456"}:
        raise ValueError("No datasheet profile catalogue for this camera model")
    usb = str(device.get("usb_type", ""))
    if usb.startswith("3."):
        color_table, depth_table = COLOR_USB3, DEPTH_USB3
    elif usb.startswith("2."):
        color_table, depth_table = COLOR_USB2, DEPTH_USB2
    else:
        raise ValueError("USB link type unavailable; detect the camera again")
    if device.get("profile_error"):
        raise ValueError(f"Cannot read stream profiles: {device['profile_error']}")
    colors, depths = set(), set()
    for mode in device.get("profiles", []):
        if not isinstance(mode, dict):
            continue
        w, h, fps = (mode.get(k) for k in ("w", "h", "fps"))
        if any(type(v) is not int or v <= 0 for v in (w, h, fps)):
            continue
        fmt = mode.get("fmt")
        if mode.get("stream") == "color" and fmt in ("bgr8", "rgb8", "yuyv"):
            if fps in color_table.get((w, h), ()):
                colors.add((w, h, fmt, fps))
        elif mode.get("stream") == "depth" and fmt == "z16":
            if fps in depth_table.get((w, h), ()):
                depths.add((w, h, fps))
    pairs = [c + d for c in sorted(colors) for d in sorted(depths)
             if usb.startswith("3.") or ((c[0], c[1], c[3]), d) in USB2_PAIRS]
    if not pairs:
        raise ValueError("No documented RGB-D pairs match the SDK profiles and USB link")
    return pairs


def config_profile(cfg) -> tuple:
    return (cfg.COLOR_WIDTH, cfg.COLOR_HEIGHT, cfg.COLOR_FORMAT, cfg.COLOR_FPS,
            cfg.DEPTH_WIDTH, cfg.DEPTH_HEIGHT, cfg.DEPTH_FPS)


def apply_profile(cfg, profile):
    (cfg.COLOR_WIDTH, cfg.COLOR_HEIGHT, cfg.COLOR_FORMAT, cfg.COLOR_FPS,
     cfg.DEPTH_WIDTH, cfg.DEPTH_HEIGHT, cfg.DEPTH_FPS) = profile
