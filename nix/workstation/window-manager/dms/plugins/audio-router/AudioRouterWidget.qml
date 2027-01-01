pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Services.Pipewire
import qs.Common
import qs.DCommon.Widgets
import qs.Modules.Plugins
import "AudioModel.js" as AudioModel

PluginComponent {
    id: root

    readonly property string audioController: String(pluginData.audioController || "funforgiven-audioctl")
    readonly property var channelDefinitions: Array.isArray(pluginData.channels) && pluginData.channels.length > 0 ? pluginData.channels : [
        {
            id: "system",
            label: "System",
            sinkName: "funforgiven.audio.channel.system"
        },
        {
            id: "voice",
            label: "Voice Chat",
            sinkName: "funforgiven.audio.channel.voice"
        },
        {
            id: "music",
            label: "Music",
            sinkName: "funforgiven.audio.channel.music"
        }
    ]

    property var channels: []
    property var physicalInputs: []
    property var defaultInput: null
    property var appGroups: []
    property var pendingKeys: ({})
    property string errorText: ""

    pillIcon: "tune"
    popoutWidth: 420
    popoutHeight: 460

    function _nodeRecord(node) {
        if (!node)
            return null;
        return {
            ref: node,
            id: node.id,
            name: node.name,
            description: node.description,
            nickname: node.nickname,
            type: node.type,
            isSink: node.isSink,
            isStream: node.isStream,
            ready: node.ready,
            routeAvailable: node.routeAvailable,
            properties: node.ready ? node.properties : ({})
        };
    }

    function _linkRecord(link) {
        if (!link || !link.source || !link.target)
            return null;
        return {
            sourceId: link.source.id,
            targetId: link.target.id,
            usable: link.state !== PwLinkState.Error && link.state !== PwLinkState.Unlinked
        };
    }

    function rebuild() {
        const nodes = Pipewire.nodes.values.map(_nodeRecord).filter(n => n !== null);
        const links = Pipewire.linkGroups.values.map(_linkRecord).filter(l => l !== null);
        const defaultSourceId = Pipewire.defaultAudioSource ? Pipewire.defaultAudioSource.id : null;
        const snapshot = AudioModel.buildSnapshot(channelDefinitions, nodes, links, PwNodeType.AudioOutStream, PwNodeType.AudioSource, defaultSourceId);
        channels = snapshot.channels;
        physicalInputs = snapshot.inputs;
        defaultInput = snapshot.defaultInput;
        appGroups = snapshot.groups;
    }

    function scheduleRebuild() {
        rebuildTimer.restart();
    }

    function shortLabel(channel) {
        if (channel.id === "voice")
            return "Voice";
        return channel.label;
    }

    function selectMicrophoneByLabel(label) {
        for (let i = 0; i < physicalInputs.length; i += 1) {
            const candidate = physicalInputs[i];
            if (candidate.label === label && candidate.available && candidate.node) {
                Pipewire.preferredDefaultAudioSource = candidate.node;
                scheduleRebuild();
                return;
            }
        }
    }

    function _setPending(groupKey, channelId) {
        const next = Object.assign({}, pendingKeys);
        if (channelId)
            next[groupKey] = channelId;
        else
            delete next[groupKey];
        pendingKeys = next;
    }

    function moveGroup(group, targetChannelId) {
        if (!group || !group.streams || group.streams.length === 0)
            return;
        const toMove = group.streams.filter(s => String(s.channelId || "") !== String(targetChannelId));
        if (toMove.length === 0)
            return;

        errorText = "";
        _setPending(group.key, targetChannelId);
        let remaining = toMove.length;

        toMove.forEach(streamRef => {
            const proc = moveProcessComponent.createObject(root, {
                command: [root.audioController, "move-stream", String(streamRef.id), String(streamRef.serial), String(targetChannelId)],
                groupKey: group.key
            });
            proc.finished.connect((exitCode, err) => {
                if (exitCode !== 0)
                    root.errorText = err || ("Failed to move " + group.label);
                remaining -= 1;
                if (remaining <= 0) {
                    root._setPending(group.key, "");
                    root.scheduleRebuild();
                }
                proc.destroy();
            });
            proc.running = true;
        });
    }

    Component.onCompleted: scheduleRebuild()

    Timer {
        id: rebuildTimer
        interval: 30
        repeat: false
        onTriggered: root.rebuild()
    }

    PwObjectTracker {
        objects: Pipewire.nodes.values.concat(Pipewire.linkGroups.values)
    }

    Connections {
        target: Pipewire.nodes
        function onValuesChanged() {
            root.scheduleRebuild();
        }
    }

    Connections {
        target: Pipewire.linkGroups
        function onValuesChanged() {
            root.scheduleRebuild();
        }
    }

    Connections {
        target: Pipewire
        function onReadyChanged() {
            root.scheduleRebuild();
        }
        function onDefaultAudioSourceChanged() {
            root.scheduleRebuild();
        }
        function onDefaultConfiguredAudioSourceChanged() {
            root.scheduleRebuild();
        }
    }

    Instantiator {
        model: Pipewire.nodes
        delegate: QtObject {
            id: nodeWatcher
            required property var modelData
            property Connections _conns: Connections {
                target: nodeWatcher.modelData
                function onPropertiesChanged() {
                    root.scheduleRebuild();
                }
                function onReadyChanged() {
                    root.scheduleRebuild();
                }
                function onRouteAvailabilityChanged() {
                    root.scheduleRebuild();
                }
            }
        }
    }

    Instantiator {
        model: Pipewire.linkGroups
        delegate: QtObject {
            id: linkWatcher
            required property var modelData
            property Connections _conns: Connections {
                target: linkWatcher.modelData
                function onStateChanged() {
                    root.scheduleRebuild();
                }
            }
        }
    }

    Component {
        id: moveProcessComponent

        Process {
            id: moveProc
            property string groupKey: ""
            signal finished(int exitCode, string errorMessage)

            stdout: StdioCollector {}
            stderr: StdioCollector {
                id: errCollector
            }

            onExited: exitCode => {
                finished(exitCode, String(errCollector.text || "").trim());
            }
        }
    }

    popoutContent: Component {
        ColumnLayout {
            id: content
            width: parent ? parent.width : root.popoutWidth
            spacing: Theme.spacingM

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spacingS

                DIcon {
                    name: "tune"
                    size: Theme.iconSize
                    color: Theme.primary
                }

                StyledText {
                    Layout.fillWidth: true
                    text: "Audio Router"
                    font.pixelSize: Theme.fontSizeLarge
                    font.weight: Font.DemiBold
                    color: Theme.onSurface
                }

                StyledText {
                    text: root.appGroups.length === 1 ? "1 app" : root.appGroups.length + " apps"
                    font.pixelSize: Theme.fontSizeSmall
                    color: Theme.onSurfaceVariant
                }
            }

            StyledRect {
                Layout.fillWidth: true
                visible: root.errorText.length > 0
                implicitHeight: errRow.implicitHeight + Theme.spacingS * 2
                radius: Theme.cornerRadiusM
                color: Theme.withAlpha(Theme.error, 0.16)

                RowLayout {
                    id: errRow
                    anchors.fill: parent
                    anchors.margins: Theme.spacingS
                    spacing: Theme.spacingS

                    StyledText {
                        Layout.fillWidth: true
                        text: root.errorText
                        font.pixelSize: Theme.fontSizeSmall
                        color: Theme.error
                        wrapMode: Text.WordWrap
                    }

                    DActionButton {
                        iconName: "close"
                        iconSize: Theme.iconSizeSmall
                        onClicked: root.errorText = ""
                    }
                }
            }

            StyledRect {
                Layout.fillWidth: true
                implicitHeight: micColumn.implicitHeight + Theme.spacingM * 2
                radius: Theme.cornerRadiusL
                color: Theme.cardSurface

                ColumnLayout {
                    id: micColumn
                    anchors.fill: parent
                    anchors.margins: Theme.spacingM
                    spacing: Theme.spacingS

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spacingXS

                        DIcon {
                            name: "mic"
                            size: Theme.iconSizeSmall
                            color: Theme.onSurfaceVariant
                        }

                        StyledText {
                            Layout.fillWidth: true
                            text: "Default microphone"
                            font.pixelSize: Theme.fontSizeSmall
                            font.weight: Font.DemiBold
                            color: Theme.onSurfaceVariant
                        }
                    }

                    DDropdown {
                        Layout.fillWidth: true
                        showLabel: false
                        dropdownWidth: Math.max(200, micColumn.width)
                        options: root.physicalInputs.filter(i => i.available).map(i => i.label)
                        currentValue: root.defaultInput ? root.defaultInput.label : ""
                        enabled: options.length > 0
                        onValueChanged: value => root.selectMicrophoneByLabel(value)
                    }
                }
            }

            StyledRect {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 220
                radius: Theme.cornerRadiusL
                color: Theme.cardSurface

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: Theme.spacingM
                    spacing: Theme.spacingS

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spacingXS

                        DIcon {
                            name: "graphic_eq"
                            size: Theme.iconSizeSmall
                            color: Theme.onSurfaceVariant
                        }

                        StyledText {
                            Layout.fillWidth: true
                            text: "Applications"
                            font.pixelSize: Theme.fontSizeSmall
                            font.weight: Font.DemiBold
                            color: Theme.onSurfaceVariant
                        }
                    }

                    Flickable {
                        id: appFlick
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        contentWidth: width
                        contentHeight: appCol.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds

                        ColumnLayout {
                            id: appCol
                            width: appFlick.width
                            spacing: Theme.spacingS

                            StyledText {
                                Layout.fillWidth: true
                                Layout.topMargin: Theme.spacingL
                                visible: root.appGroups.length === 0
                                text: Pipewire.ready ? "No active audio" : "Connecting to PipeWire…"
                                horizontalAlignment: Text.AlignHCenter
                                font.pixelSize: Theme.fontSizeMedium
                                color: Theme.onSurfaceVariant
                            }

                            Repeater {
                                model: root.appGroups

                                delegate: StyledRect {
                                    id: appCard
                                    required property var modelData
                                    readonly property string pendingChannel: root.pendingKeys[modelData.key] || ""
                                    readonly property bool unrouted: !modelData.mixed && modelData.channelId === ""

                                    Layout.fillWidth: true
                                    implicitHeight: cardBody.implicitHeight + Theme.spacingS * 2
                                    radius: Theme.cornerRadiusM
                                    color: Theme.chipSurface

                                    ColumnLayout {
                                        id: cardBody
                                        anchors.fill: parent
                                        anchors.margins: Theme.spacingS
                                        spacing: Theme.spacingXS

                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: Theme.spacingXS

                                            StyledText {
                                                Layout.fillWidth: true
                                                text: appCard.modelData.label
                                                elide: Text.ElideRight
                                                font.pixelSize: Theme.fontSizeMedium
                                                font.weight: Font.Medium
                                                color: Theme.onSurface
                                            }

                                            StyledText {
                                                visible: appCard.pendingChannel.length > 0 || appCard.unrouted || appCard.modelData.mixed || appCard.modelData.streams.length > 1
                                                text: appCard.pendingChannel.length > 0 ? "Moving…" : appCard.unrouted ? "Unrouted" : appCard.modelData.mixed ? "Mixed" : appCard.modelData.streams.length + " streams"
                                                font.pixelSize: Theme.fontSizeSmall
                                                color: (appCard.unrouted || appCard.modelData.mixed) ? Theme.warning : Theme.onSurfaceVariant
                                            }
                                        }

                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: Theme.spacingXS

                                            Repeater {
                                                model: root.channels

                                                delegate: DButton {
                                                    id: chanBtn
                                                    required property var modelData
                                                    readonly property bool active: !appCard.modelData.mixed && appCard.modelData.channelId === modelData.id

                                                    Layout.fillWidth: true
                                                    Layout.preferredWidth: 1
                                                    text: root.shortLabel(modelData)
                                                    variant: active ? "filled" : "tonal"
                                                    buttonHeight: 30
                                                    minimumWidth: 0
                                                    enabled: modelData.ready && appCard.pendingChannel.length === 0
                                                    onClicked: root.moveGroup(appCard.modelData, modelData.id)
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
