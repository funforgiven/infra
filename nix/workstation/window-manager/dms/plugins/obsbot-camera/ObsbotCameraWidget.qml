pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import qs.Common
import qs.DCommon.Widgets
import qs.Modules.Plugins

PluginComponent {
    id: root

    property int section: 0
    property int ptzStepDegrees: 5

    readonly property var sections: [
        {
            label: "Framing",
            icon: "open_with"
        },
        {
            label: "Exposure",
            icon: "wb_sunny"
        },
        {
            label: "Color",
            icon: "palette"
        },
        {
            label: "Focus",
            icon: "center_focus_strong"
        }
    ]

    readonly property var settingsGroups: section === 1 ? [
        {
            title: "Exposure",
            icon: "wb_sunny",
            keys: ["auto_exposure", "exposure_time_absolute", "gain", "backlight_compensation"],
            hdr: true
        },
        {
            title: "White balance",
            icon: "thermostat",
            keys: ["white_balance_automatic", "white_balance_temperature", "red_balance", "blue_balance"]
        }
    ] : section === 2 ? [
        {
            title: "Tone",
            icon: "tune",
            keys: ["brightness", "contrast", "saturation"]
        },
        {
            title: "Detail",
            icon: "palette",
            keys: ["sharpness", "hue", "power_line_frequency"]
        }
    ] : [
        {
            title: "Focus",
            icon: "center_focus_strong",
            keys: ["focus_automatic_continuous", "focus_absolute"]
        }
    ]

    ObsbotService {
        id: camera
        cameraController: String(root.pluginData.cameraController || "obsbot-control")
        watching: root.interactionActive
    }

    pillIcon: camera.awake ? "videocam" : "videocam_off"
    pillActive: camera.awake
    popoutWidth: camera.awake ? 640 : 380
    popoutHeight: camera.awake ? 540 : 240

    popoutContent: Component {
        ColumnLayout {
            id: main
            width: parent ? parent.width : root.popoutWidth
            spacing: Theme.spacingM

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spacingS

                DIcon {
                    name: camera.awake ? "videocam" : "videocam_off"
                    size: Theme.iconSize
                    color: camera.awake ? Theme.primary : Theme.onSurfaceVariant
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    StyledText {
                        text: "OBSBOT Tiny 3"
                        font.pixelSize: Theme.fontSizeLarge
                        font.weight: Font.DemiBold
                        color: Theme.onSurface
                    }

                    RowLayout {
                        spacing: Theme.spacingXS

                        Rectangle {
                            width: 6
                            height: 6
                            radius: 3
                            color: camera.awake ? Theme.success : Theme.onSurfaceVariant
                        }

                        StyledText {
                            text: camera.state.connected !== true ? "Disconnected" : camera.modalBusy ? "Updating…" : camera.awake ? "Ready" : "Sleeping"
                            font.pixelSize: Theme.fontSizeSmall
                            color: Theme.onSurfaceVariant
                        }
                    }
                }

                DActionButton {
                    iconName: "power_settings_new"
                    iconColor: camera.awake ? Theme.primary : Theme.onSurfaceVariant
                    tooltipText: camera.awake ? "Put camera to sleep" : "Wake camera"
                    enabled: camera.state.connected === true && !camera.modalBusy
                    onClicked: camera.request(camera.awake ? "sleep" : "wake")
                }
            }

            StyledRect {
                Layout.fillWidth: true
                visible: camera.awake
                implicitHeight: tabRow.implicitHeight + Theme.spacingXS * 2
                radius: Theme.cornerRadiusM
                color: Theme.cardSurface

                RowLayout {
                    id: tabRow
                    anchors.fill: parent
                    anchors.margins: Theme.spacingXS
                    spacing: Theme.spacingXS

                    Repeater {
                        model: root.sections

                        delegate: DButton {
                            id: tabBtn
                            required property var modelData
                            required property int index

                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            minimumWidth: 0
                            buttonHeight: 34
                            text: modelData.label
                            iconName: modelData.icon
                            variant: root.section === index ? "filled" : "text"
                            onClicked: root.section = index
                        }
                    }
                }
            }

            StyledText {
                Layout.fillWidth: true
                visible: text.length > 0
                text: camera.error || camera.state.error || camera.state.profileError || camera.state.settingsError || ""
                font.pixelSize: Theme.fontSizeSmall
                color: Theme.error
                wrapMode: Text.WordWrap
            }

            Flickable {
                id: viewport
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: width
                contentHeight: body.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds

                ColumnLayout {
                    id: body
                    width: viewport.width
                    spacing: Theme.spacingM

                    Item {
                        Layout.fillWidth: true
                        visible: !camera.awake
                        implicitHeight: 90

                        DButton {
                            anchors.centerIn: parent
                            text: camera.state.connected === true ? "Wake camera" : "Camera disconnected"
                            iconName: camera.state.connected === true ? "power_settings_new" : "videocam_off"
                            enabled: camera.state.connected === true && !camera.modalBusy
                            onClicked: camera.request("wake")
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: camera.awake && root.section === 0
                        spacing: Theme.spacingM

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spacingM

                            StyledRect {
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                Layout.fillHeight: true
                                implicitHeight: ptzCol.implicitHeight + Theme.spacingM * 2
                                radius: Theme.cornerRadiusL
                                color: Theme.cardSurface

                                ColumnLayout {
                                    id: ptzCol
                                    anchors.fill: parent
                                    anchors.margins: Theme.spacingM
                                    spacing: Theme.spacingS

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingXS

                                        DIcon {
                                            name: "open_with"
                                            size: Theme.iconSizeSmall
                                            color: Theme.onSurfaceVariant
                                        }

                                        StyledText {
                                            Layout.fillWidth: true
                                            text: "Pan & tilt"
                                            font.pixelSize: Theme.fontSizeSmall
                                            font.weight: Font.DemiBold
                                            color: Theme.onSurfaceVariant
                                        }
                                    }

                                    Item {
                                        Layout.fillWidth: true
                                        implicitHeight: 152

                                        StyledRect {
                                            width: 148
                                            height: 148
                                            anchors.centerIn: parent
                                            radius: 74
                                            color: Theme.chipSurface
                                            border.color: Theme.outline
                                            border.width: 1
                                            enabled: camera.awake && !camera.modalBusy

                                            Repeater {
                                                model: [
                                                    {
                                                        direction: "up",
                                                        icon: "keyboard_arrow_up",
                                                        x: 54,
                                                        y: 6
                                                    },
                                                    {
                                                        direction: "left",
                                                        icon: "keyboard_arrow_left",
                                                        x: 6,
                                                        y: 54
                                                    },
                                                    {
                                                        direction: "right",
                                                        icon: "keyboard_arrow_right",
                                                        x: 102,
                                                        y: 54
                                                    },
                                                    {
                                                        direction: "down",
                                                        icon: "keyboard_arrow_down",
                                                        x: 54,
                                                        y: 102
                                                    }
                                                ]

                                                delegate: DActionButton {
                                                    id: dirBtn
                                                    required property var modelData
                                                    x: modelData.x
                                                    y: modelData.y
                                                    buttonSize: 40
                                                    iconName: modelData.icon
                                                    tooltipText: "Move " + modelData.direction + " (" + root.ptzStepDegrees + "°)"
                                                    autoRepeat: true
                                                    autoRepeatDelay: 220
                                                    autoRepeatInterval: 160
                                                    onClicked: camera.request("nudge", {
                                                        direction: modelData.direction,
                                                        degrees: root.ptzStepDegrees
                                                    })
                                                }
                                            }

                                            DActionButton {
                                                anchors.centerIn: parent
                                                buttonSize: 42
                                                iconName: "center_focus_strong"
                                                tooltipText: "Center camera"
                                                onClicked: camera.request("center")
                                            }
                                        }
                                    }

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingXS

                                        Repeater {
                                            model: [3, 5, 10, 15]

                                            delegate: DButton {
                                                required property int modelData
                                                Layout.fillWidth: true
                                                Layout.preferredWidth: 1
                                                minimumWidth: 0
                                                buttonHeight: 28
                                                text: modelData + "°"
                                                variant: root.ptzStepDegrees === modelData ? "filled" : "tonal"
                                                onClicked: root.ptzStepDegrees = modelData
                                            }
                                        }
                                    }
                                }
                            }

                            StyledRect {
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                Layout.fillHeight: true
                                implicitHeight: framingCol.implicitHeight + Theme.spacingM * 2
                                radius: Theme.cornerRadiusL
                                color: Theme.cardSurface

                                ColumnLayout {
                                    id: framingCol
                                    anchors.fill: parent
                                    anchors.margins: Theme.spacingM
                                    spacing: Theme.spacingM

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingXS

                                        DIcon {
                                            name: "face_retouching_natural"
                                            size: Theme.iconSizeSmall
                                            color: Theme.onSurfaceVariant
                                        }

                                        StyledText {
                                            Layout.fillWidth: true
                                            text: "Framing"
                                            font.pixelSize: Theme.fontSizeSmall
                                            font.weight: Font.DemiBold
                                            color: Theme.onSurfaceVariant
                                        }
                                    }

                                    DToggle {
                                        Layout.fillWidth: true
                                        text: "Human tracking"
                                        checked: camera.state.tracking === true
                                        enabled: camera.awake && !camera.modalBusy
                                        onToggled: checked => camera.request("tracking", {
                                                value: checked
                                            })
                                    }

                                    Rectangle {
                                        Layout.fillWidth: true
                                        height: 1
                                        color: Theme.outline
                                        opacity: 0.4
                                    }

                                    CameraControlRow {
                                        Layout.fillWidth: true
                                        visible: camera.state.controls.zoom_absolute !== undefined
                                        service: camera
                                        controlKey: "zoom_absolute"
                                        control: camera.state.controls.zoom_absolute || {
                                            name: "Zoom",
                                            type: 1,
                                            value: null,
                                            default: 0,
                                            minimum: 0,
                                            maximum: 100,
                                            step: 1
                                        }
                                    }

                                    Item {
                                        Layout.fillHeight: true
                                    }
                                }
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spacingS

                            Repeater {
                                model: camera.state.presets || []

                                delegate: StyledRect {
                                    id: presetCard
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 1
                                    implicitHeight: 54
                                    radius: Theme.cornerRadiusM
                                    color: Theme.cardSurface

                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.margins: Theme.spacingXS
                                        spacing: Theme.spacingXS

                                        DButton {
                                            Layout.fillWidth: true
                                            Layout.fillHeight: true
                                            minimumWidth: 0
                                            variant: "text"
                                            text: ({
                                                    call: "Normal call",
                                                    close: "Close-up",
                                                    standing: "Wide standing"
                                                })[presetCard.modelData.id] || presetCard.modelData.label
                                            iconName: ({
                                                    call: "videocam",
                                                    close: "person",
                                                    standing: "accessibility_new"
                                                })[presetCard.modelData.id] || "videocam"
                                            enabled: camera.awake && presetCard.modelData.saved === true && !camera.modalBusy
                                            onClicked: camera.request("recall-preset", {
                                                preset: presetCard.modelData.id
                                            })
                                        }

                                        DActionButton {
                                            iconName: "save"
                                            iconSize: Theme.iconSizeSmall
                                            tooltipText: camera.state.tracking === true ? "Turn tracking off to save" : presetCard.modelData.saved ? "Replace saved preset" : "Save current framing and image"
                                            enabled: camera.awake && camera.state.positionReadable === true && camera.state.tracking !== true && !camera.modalBusy
                                            onClicked: camera.request("save-preset", {
                                                preset: presetCard.modelData.id
                                            })
                                        }
                                    }
                                }
                            }
                        }
                    }

                    GridLayout {
                        Layout.fillWidth: true
                        visible: camera.awake && root.section !== 0
                        columns: root.section === 3 ? 1 : 2
                        columnSpacing: Theme.spacingM
                        rowSpacing: Theme.spacingM

                        Repeater {
                            model: root.settingsGroups

                            delegate: StyledRect {
                                id: groupCard
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                Layout.alignment: Qt.AlignTop
                                implicitHeight: groupBody.implicitHeight + Theme.spacingM * 2
                                radius: Theme.cornerRadiusL
                                color: Theme.cardSurface

                                ColumnLayout {
                                    id: groupBody
                                    anchors.fill: parent
                                    anchors.margins: Theme.spacingM
                                    spacing: Theme.spacingS

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingXS

                                        DIcon {
                                            name: groupCard.modelData.icon
                                            size: Theme.iconSizeSmall
                                            color: Theme.onSurfaceVariant
                                        }

                                        StyledText {
                                            Layout.fillWidth: true
                                            text: groupCard.modelData.title
                                            font.pixelSize: Theme.fontSizeSmall
                                            font.weight: Font.DemiBold
                                            color: Theme.onSurfaceVariant
                                        }
                                    }

                                    Repeater {
                                        model: groupCard.modelData.keys.filter(key => camera.state.controls[key] !== undefined)

                                        delegate: CameraControlRow {
                                            required property string modelData
                                            Layout.fillWidth: true
                                            service: camera
                                            controlKey: modelData
                                            control: camera.state.controls[modelData] || {
                                                name: modelData,
                                                type: 1,
                                                value: null
                                            }
                                        }
                                    }

                                    DToggle {
                                        Layout.fillWidth: true
                                        visible: groupCard.modelData.hdr === true
                                        text: "HDR"
                                        checked: camera.state.hdr === true
                                        enabled: camera.awake && !camera.modalBusy
                                        onToggled: checked => camera.request("hdr", {
                                                value: checked
                                            })
                                    }
                                }
                            }
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spacingS

                DIcon {
                    name: "mic_off"
                    size: Theme.iconSizeSmall
                    color: camera.privateAudio ? Theme.onSurfaceVariant : Theme.warning
                }

                StyledText {
                    text: camera.privateAudio ? "Mic off" : "Privacy unconfirmed"
                    font.pixelSize: Theme.fontSizeSmall
                    color: camera.privateAudio ? Theme.onSurfaceVariant : Theme.warning
                }

                DIcon {
                    visible: camera.privateAudio
                    name: "voice_over_off"
                    size: Theme.iconSizeSmall
                    color: Theme.onSurfaceVariant
                }

                StyledText {
                    visible: camera.privateAudio
                    text: "Voice off"
                    font.pixelSize: Theme.fontSizeSmall
                    color: Theme.onSurfaceVariant
                }

                Item {
                    Layout.fillWidth: true
                }

                StyledText {
                    visible: camera.awake && root.section !== 0
                    text: "Auto-saved"
                    font.pixelSize: Theme.fontSizeSmall
                    color: Theme.onSurfaceVariant
                }
            }
        }
    }
}
