pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import qs.Common
import qs.DCommon.Widgets
import qs.Modules.Plugins

PluginComponent {
    id: root

    property int activeTab: 0
    property int ptzStepDegrees: 5

    readonly property var camera: (pluginService && pluginService.pluginDaemonInstances && pluginService.pluginDaemonInstances[pluginId]) || null
    readonly property string watcherKey: (parentScreen ? parentScreen.name : "bar") + ":" + (widgetInstanceId || "default")
    readonly property var cameraState: (camera && camera.state) || ({
            connected: false,
            awake: false,
            controls: {},
            presets: []
        })
    readonly property bool cameraConnected: cameraState.connected === true
    readonly property bool cameraAwake: !!camera && camera.awake
    readonly property bool cameraModalBusy: !!camera && camera.modalBusy
    readonly property bool cameraPrivateAudio: !!camera && camera.privateAudio
    readonly property string cameraError: (camera && camera.error) || cameraState.error || cameraState.profileError || cameraState.settingsError || ""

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

    readonly property var settingsGroups: activeTab === 1 ? [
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
    ] : activeTab === 2 ? [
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

    function sendRequest(action, parameters) {
        if (camera)
            camera.request(action, parameters);
    }

    function syncWatching() {
        if (camera)
            camera.setWatching(watcherKey, interactionActive);
    }

    onInteractionActiveChanged: syncWatching()
    onCameraChanged: syncWatching()
    Component.onDestruction: {
        if (camera)
            camera.setWatching(watcherKey, false);
    }

    pillIcon: cameraAwake ? "videocam" : "videocam_off"
    pillActive: cameraAwake
    popoutWidth: cameraAwake ? 640 : 380
    popoutHeight: cameraAwake ? 540 : 240

    popoutContent: Component {
        ColumnLayout {
            id: main
            width: parent ? parent.width : root.popoutWidth
            spacing: Theme.spacingM

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spacingS

                DIcon {
                    name: root.cameraAwake ? "videocam" : "videocam_off"
                    size: Theme.iconSize
                    color: root.cameraAwake ? Theme.primary : Theme.onSurfaceVariant
                }

                ColumnLayout {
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
                            color: root.cameraAwake ? Theme.success : Theme.onSurfaceVariant
                        }

                        StyledText {
                            text: !root.cameraConnected ? "Disconnected" : root.cameraModalBusy ? "Updating…" : root.cameraAwake ? "Ready" : "Sleeping"
                            font.pixelSize: Theme.fontSizeSmall
                            color: Theme.onSurfaceVariant
                        }
                    }
                }

                Item {
                    Layout.fillWidth: true
                }

                DActionButton {
                    iconName: "power_settings_new"
                    iconColor: root.cameraAwake ? Theme.primary : Theme.onSurfaceVariant
                    tooltipText: root.cameraAwake ? "Put camera to sleep" : "Wake camera"
                    enabled: root.cameraConnected && !root.cameraModalBusy
                    onClicked: root.sendRequest(root.cameraAwake ? "sleep" : "wake")
                }
            }

            StyledRect {
                Layout.fillWidth: true
                visible: root.cameraAwake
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
                            variant: root.activeTab === index ? "filled" : "text"
                            onClicked: root.activeTab = index
                        }
                    }
                }
            }

            StyledText {
                Layout.fillWidth: true
                visible: text.length > 0
                text: root.cameraError
                font.pixelSize: Theme.fontSizeSmall
                color: Theme.error
                wrapMode: Text.WordWrap
            }

            Flickable {
                id: viewport
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(body.implicitHeight, 440)
                Layout.minimumHeight: Math.min(body.implicitHeight, 90)
                implicitHeight: Math.min(body.implicitHeight, 440)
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
                        visible: !root.cameraAwake
                        implicitHeight: 90

                        DButton {
                            anchors.centerIn: parent
                            text: root.cameraConnected ? "Wake camera" : "Camera disconnected"
                            iconName: root.cameraConnected ? "power_settings_new" : "videocam_off"
                            enabled: root.cameraConnected && !root.cameraModalBusy
                            onClicked: root.sendRequest("wake")
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: root.cameraAwake && root.activeTab === 0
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
                                            enabled: root.cameraAwake && !root.cameraModalBusy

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
                                                    onClicked: root.sendRequest("nudge", {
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
                                                onClicked: root.sendRequest("center")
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
                                        checked: root.cameraState.tracking === true
                                        enabled: root.cameraAwake && !root.cameraModalBusy
                                        onToggled: checked => root.sendRequest("tracking", {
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
                                        visible: root.cameraState.controls.zoom_absolute !== undefined
                                        service: root.camera
                                        controlKey: "zoom_absolute"
                                        control: root.cameraState.controls.zoom_absolute || {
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
                                model: root.cameraState.presets || []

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
                                            enabled: root.cameraAwake && presetCard.modelData.saved === true && !root.cameraModalBusy
                                            onClicked: root.sendRequest("recall-preset", {
                                                preset: presetCard.modelData.id
                                            })
                                        }

                                        DActionButton {
                                            iconName: "save"
                                            iconSize: Theme.iconSizeSmall
                                            tooltipText: root.cameraState.tracking === true ? "Turn tracking off to save" : presetCard.modelData.saved ? "Replace saved preset" : "Save current framing and image"
                                            enabled: root.cameraAwake && root.cameraState.positionReadable === true && root.cameraState.tracking !== true && !root.cameraModalBusy
                                            onClicked: root.sendRequest("save-preset", {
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
                        visible: root.cameraAwake && root.activeTab !== 0
                        columns: root.activeTab === 3 ? 1 : 2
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
                                        model: groupCard.modelData.keys.filter(key => root.cameraState.controls[key] !== undefined)

                                        delegate: CameraControlRow {
                                            required property string modelData
                                            Layout.fillWidth: true
                                            service: root.camera
                                            controlKey: modelData
                                            control: root.cameraState.controls[modelData] || {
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
                                        checked: root.cameraState.hdr === true
                                        enabled: root.cameraAwake && !root.cameraModalBusy
                                        onToggled: checked => root.sendRequest("hdr", {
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
                    color: root.cameraPrivateAudio ? Theme.onSurfaceVariant : Theme.warning
                }

                StyledText {
                    text: root.cameraPrivateAudio ? "Mic off" : "Privacy unconfirmed"
                    font.pixelSize: Theme.fontSizeSmall
                    color: root.cameraPrivateAudio ? Theme.onSurfaceVariant : Theme.warning
                }

                DIcon {
                    visible: root.cameraPrivateAudio
                    name: "voice_over_off"
                    size: Theme.iconSizeSmall
                    color: Theme.onSurfaceVariant
                }

                StyledText {
                    visible: root.cameraPrivateAudio
                    text: "Voice off"
                    font.pixelSize: Theme.fontSizeSmall
                    color: Theme.onSurfaceVariant
                }

                Item {
                    Layout.fillWidth: true
                }

                StyledText {
                    visible: root.cameraAwake && root.activeTab !== 0
                    text: "Auto-saved"
                    font.pixelSize: Theme.fontSizeSmall
                    color: Theme.onSurfaceVariant
                }
            }
        }
    }
}
