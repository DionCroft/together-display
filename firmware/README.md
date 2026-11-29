# Firmware implementation area

This directory currently contains requirements only. There is no flashable firmware, confirmed board configuration or verified build command yet.

Implement C++ firmware using the verified board's supported Arduino/ESP-IDF stack and LVGL. Pin a compatible dependency set after establishing the vendor demonstration baseline.

Separate board support, UI, message transport, local lighting and environmental readings behind clear interfaces. Keep network and BLE work asynchronous to the UI. The light controller should use the local BLE connection; internet availability must not gate ordinary local controls.

Environmental sensing is **disabled by default**. Use the protocol states `disabled`, `not_connected`, `warming_up`, `ok`, `stale` and `error`, and represent unavailable values explicitly rather than as zero. A missing BME688 must never block boot or messaging. Demo data must be clearly labelled and separate from live state.

Expose only lighting controls supported by the selected bulb. Pairing, persistent bonds, state feedback and reconnection are part of the implementation; Bluetooth capability alone does not prove Hue compatibility.

Follow the [bring-up checklist](../docs/hardware-bringup.md). Report host-side validation, successful firmware compilation and physical-device tests separately.
