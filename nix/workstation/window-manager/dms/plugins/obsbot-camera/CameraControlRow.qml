pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import qs.Common
import qs.DCommon.Widgets

ColumnLayout {
    id: root

    required property var service
    required property string controlKey
    required property var control

    readonly property string displayName: ({
            "zoom_absolute": "Zoom",
            "auto_exposure": "Mode",
            "exposure_time_absolute": "Shutter",
            "white_balance_automatic": "Automatic",
            "white_balance_temperature": "Temperature",
            "focus_automatic_continuous": "Autofocus",
            "focus_absolute": "Focus distance",
            "power_line_frequency": "Anti-flicker",
            "backlight_compensation": "Backlight",
            "red_balance": "Red",
            "blue_balance": "Blue"
        })[controlKey] || control.name
    readonly property bool available: control.inactive !== true && control.value !== null

    function valueText(value) {
        if (controlKey === "exposure_time_absolute")
            return (value / 10).toFixed(1) + " ms";
        if (controlKey === "white_balance_temperature")
            return String(value) + " K";
        return String(value);
    }

    function optionLabel(option) {
        if (controlKey === "auto_exposure") {
            return ({
                    0: "Auto",
                    1: "Manual",
                    2: "Shutter",
                    3: "Aperture"
                })[option.value] || option.label;
        }
        if (controlKey === "power_line_frequency") {
            return ({
                    0: "Off",
                    1: "50 Hz",
                    2: "60 Hz",
                    3: "Auto"
                })[option.value] || option.label;
        }
        return option.label;
    }

    function setValue(value) {
        if (service)
            service.request("set", {
                control: controlKey,
                value: value
            });
    }

    enabled: !!service && service.awake && available
    spacing: Theme.spacingXS

    DToggle {
        Layout.fillWidth: true
        visible: root.control.type === 2
        text: root.displayName
        checked: root.control.value === 1
        onToggled: checked => root.setValue(checked ? 1 : 0)
    }

    RowLayout {
        Layout.fillWidth: true
        visible: root.control.type !== 2
        spacing: Theme.spacingS

        StyledText {
            Layout.fillWidth: true
            text: root.displayName
            font.pixelSize: Theme.fontSizeSmall
            color: root.enabled ? Theme.onSurface : Theme.onSurfaceVariant
        }

        StyledText {
            visible: root.control.type === 1
            isMonospace: true
            text: root.control.inactive === true ? "Auto" : root.control.value === null ? "—" : root.valueText(slider.value)
            font.pixelSize: Theme.fontSizeSmall
            color: Theme.onSurfaceVariant
        }
    }

    RowLayout {
        Layout.fillWidth: true
        visible: root.control.type === 3
        spacing: Theme.spacingXS

        Repeater {
            model: root.control.options || []

            delegate: DButton {
                id: optBtn
                required property var modelData
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                minimumWidth: 0
                buttonHeight: 30
                text: root.optionLabel(modelData)
                variant: root.control.value === modelData.value ? "filled" : "tonal"
                onClicked: root.setValue(modelData.value)
            }
        }
    }

    DSlider {
        id: slider
        Layout.fillWidth: true
        visible: root.control.type === 1
        value: root.control.value === null ? (root.control.default || 0) : root.control.value
        minimum: root.control.minimum || 0
        maximum: root.control.maximum || 100
        step: Math.max(1, root.control.step || 1)
        showValue: false
        wheelEnabled: false
        onSliderDragFinished: finalValue => root.setValue(Math.round(finalValue))
    }
}
