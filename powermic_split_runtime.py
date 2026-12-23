"""CircuitPython 11.0.0 patch for the Feather RP2040 USB Host.

Only a no-report-ID PowerMic collection followed by a standard keyboard is
split into two HID interfaces. Other usb_hid configurations keep their
existing behavior. MIT-licensed upstream file notices are retained.
"""
from pathlib import Path
import sys
import hashlib

ROOT = Path(sys.argv[1])
MANIFEST = {
    "shared-module/usb_hid/Device.h": "93300f0c11492119e193e4d018012a4443498ab54d067f2bb7d6974f2cefb033",
    "shared-module/usb_hid/__init__.c": "9911186ed518ed2d918fbb8bc7cff9b2f808d6819c5747c354ba6e90fa26f2c4",
    "shared-module/usb_hid/__init__.h": "3ce341b1520bd55d4e8c01a5d89b8607e3c35b7a72c9a99a6193fc7c4b4850cc",
    "shared-module/usb_hid/Device.c": "0adb0377a177e2ec86b8531aa6ba82c8ce16ed68c56cf18b94d539e14660a827",
    "supervisor/shared/usb/tusb_config.h": "6955a8c7adc42b9e702f0e6b77e2b796f630df43026391edda9d7689efa3452b",
    "shared-bindings/usb_hid/__init__.c": "f7d18b91c8ee2ed64841b8a6a070945e1cacb45a2b70b8fee31e7d7d59764c07"
}

def read(name):
    path = ROOT / name
    original = path.read_text()
    expected = MANIFEST.get(name)
    if expected and hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise SystemExit("Upstream source mismatch: " + name)
    return original

def replace(s, a, b):
    if s.count(a) != 1:
        raise SystemExit("Expected exactly one upstream match: " + a[:80])
    return s.replace(a,b,1)

def write(name,s):
    (ROOT/name).write_text(s)

name = "shared-module/usb_hid/Device.h"
s=read(name)
s=replace(s,"    uint8_t num_report_ids;","    uint8_t num_report_ids;\n    uint8_t hid_interface;")
write(name,s)

name = "shared-module/usb_hid/__init__.h"
s=read(name)
s=replace(s,"void usb_hid_gc_collect(void);","""bool usb_hid_get_device_with_report_id_on_interface(uint8_t instance, uint8_t report_id, usb_hid_device_obj_t **device_out, size_t *id_idx_out);

void usb_hid_gc_collect(void);""")
write(name,s)

name = "supervisor/shared/usb/tusb_config.h"
s=read(name)
s=replace(s,"#define CFG_TUD_HID                 CIRCUITPY_USB_HID","#define CFG_TUD_HID                 (2 * CIRCUITPY_USB_HID)")
write(name,s)

name = "shared-bindings/usb_hid/__init__.c"
s=read(name)
s=replace(s,'    { MP_ROM_QSTR(MP_QSTR_devices),         mp_const_none },',"""    { MP_ROM_QSTR(MP_QSTR_devices),         mp_const_none },
    { MP_ROM_QSTR(MP_QSTR_POWERMIC_SEPARATE_INTERFACES), mp_const_true },""")
write(name,s)

name = "shared-module/usb_hid/__init__.c"
s=read(name)
s=replace(s,"static mp_int_t num_hid_devices;","static mp_int_t num_hid_devices;\nstatic bool hid_split_powermic;")
s=replace(s,"    return sizeof(usb_hid_descriptor_template);\n}\n\n// This is the interface descriptor, not the report descriptor.\nsize_t usb_hid_add_descriptor",
"""    return sizeof(usb_hid_descriptor_template) * (hid_split_powermic ? 2 : 1);
}

// This is the interface descriptor, not the report descriptor.
static size_t usb_hid_add_single_descriptor""")
s=replace(s,"uint16_t report_descriptor_length, uint8_t boot_device) {","uint16_t report_descriptor_length, uint8_t boot_device, bool keyboard_interface) {")
s=replace(s,'    usb_add_interface_name(*current_interface_string, custom_usb_hid_interface_name, "HID");',
'    usb_add_interface_name(*current_interface_string, keyboard_interface ? "Bridge Keyboard" : custom_usb_hid_interface_name, "HID");')
marker="// Make up a fresh tuple containing the device objects saved in the static"
s=replace(s,marker,"""// Preserve the first HID interface exactly; append a separate keyboard interface.
size_t usb_hid_add_descriptor(uint8_t *descriptor_buf, descriptor_counts_t *descriptor_counts, uint8_t *current_interface_string, uint16_t report_descriptor_length, uint8_t boot_device) {
    if (!hid_split_powermic) {
        return usb_hid_add_single_descriptor(descriptor_buf, descriptor_counts, current_interface_string,
            report_descriptor_length, boot_device, false);
    }
    size_t first = usb_hid_add_single_descriptor(descriptor_buf, descriptor_counts, current_interface_string,
        hid_devices[0].report_descriptor_length, 0, false);
    return first + usb_hid_add_single_descriptor(descriptor_buf + first, descriptor_counts, current_interface_string,
        hid_devices[1].report_descriptor_length, 0, true);
}

"""+marker)
s=replace(s,"    usb_hid_set_devices_from_hid_devices();\n\n    return true;",
"""    hid_split_powermic =
        num_hid_devices == 2 && boot_device == 0 &&
        hid_devices[0].usage_page == 1 && hid_devices[0].usage == 0 &&
        hid_devices[0].num_report_ids == 1 && hid_devices[0].report_ids[0] == 0 &&
        hid_devices[0].in_report_lengths[0] == 3 &&
        hid_devices[1].usage_page == 1 && hid_devices[1].usage == 6 &&
        hid_devices[1].num_report_ids == 1 && hid_devices[1].report_ids[0] == 1 &&
        hid_devices[1].in_report_lengths[0] == 8;
    for (mp_int_t i = 0; i < num_hid_devices; i++) {
        hid_devices[i].hid_interface = hid_split_powermic ? i : 0;
    }
    usb_hid_set_devices_from_hid_devices();

    return true;""")
s=replace(s,"// Callback invoked when we receive a GET HID REPORT DESCRIPTOR",
"""bool usb_hid_get_device_with_report_id_on_interface(uint8_t instance, uint8_t report_id, usb_hid_device_obj_t **device_out, size_t *id_idx_out) {
    for (uint8_t device_idx = 0; device_idx < num_hid_devices; device_idx++) {
        usb_hid_device_obj_t *device = &hid_devices[device_idx];
        if (device->hid_interface != instance) {
            continue;
        }
        for (size_t id_idx = 0; id_idx < device->num_report_ids; id_idx++) {
            if (device->report_ids[id_idx] == report_id) {
                *device_out = device;
                *id_idx_out = id_idx;
                return true;
            }
        }
    }
    *device_out = NULL;
    return false;
}

// Callback invoked when we receive a GET HID REPORT DESCRIPTOR""")
s=replace(s,"    return (uint8_t *)hid_report_descriptor;","""    if (hid_split_powermic) {
        if (itf == 1) {
            return hid_report_descriptor + hid_devices[0].report_descriptor_length;
        }
        if (itf != 0) {
            return NULL;
        }
    }
    return (uint8_t *)hid_report_descriptor;""")
s=replace(s,"    hid_boot_device_requested = (protocol == HID_PROTOCOL_BOOT);",
"""    if (!hid_split_powermic && instance == 0) {
        hid_boot_device_requested = (protocol == HID_PROTOCOL_BOOT);
    }""")
write(name,s)

name="shared-module/usb_hid/Device.c"
s=read(name)
s=replace(s,"    self->usage_page = usage_page;","    self->hid_interface = 0;\n    self->usage_page = usage_page;")
s=s.replace("tud_hid_ready()", "tud_hid_n_ready(self->hid_interface)")
s=s.replace("tud_hid_get_protocol()", "tud_hid_n_get_protocol(self->hid_interface)")
s=replace(s,"tud_hid_report(report_id, report, len)","tud_hid_n_report(self->hid_interface, report_id, report, len)")
s=replace(s,'''        if (!tud_hid_n_report(self->hid_interface, report_id, report, len)) {
            mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("USB error"));
        }''','''        if (!tud_hid_n_report(self->hid_interface, report_id, report, len)) {
            mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("USB error"));
        }
        if (self->in_report_buffers[id_idx]) {
            memcpy(self->in_report_buffers[id_idx], report, len);
        }''')
s=s.replace("    (void)itf;\n","")
s=replace(s,"    usb_hid_device_obj_t *hid_device = NULL;","""    if (report_type != HID_REPORT_TYPE_OUTPUT || bufsize == 0) {
        return;
    }
    usb_hid_device_obj_t *hid_device = NULL;""")
s=s.replace("usb_hid_get_device_with_report_id(", "usb_hid_get_device_with_report_id_on_interface(itf, ")
s=replace(s,"            memcpy(buffer, hid_device->in_report_buffers[id_idx], reqlen);",
"""            // Bound cached input reads to the actual allocated report buffer.
            if (reqlen > hid_device->in_report_lengths[id_idx]) {
                reqlen = hid_device->in_report_lengths[id_idx];
            }
            memcpy(buffer, hid_device->in_report_buffers[id_idx], reqlen);""")
# Report ID 0 is valid on the PowerMic interface, never on the keyboard interface.
s=replace(s,"    if (report_id == 0) {","    if (report_id == 0 && bufsize > 0) {")
s=replace(s,"    if ((report_id == 0) ||",
"""    if ((report_id == 0 && hid_device &&
         hid_device->out_report_buffers[id_idx] &&
         hid_device->out_report_lengths[id_idx] == bufsize) ||""")
write(name,s)
print("Patched CircuitPython for separate PowerMic and keyboard interfaces.")
