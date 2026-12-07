pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import ".." as Shell
import "../components" as Components
import "../services" as Services
import "ClipboardModel.js" as ClipboardModel

Scope {
    id: root

    property Item anchorItem: null
    property var selectedScreen: null
    property real topInset: 56
    property bool opened: false
    property int coordinatorToken: 0
    property alias query: searchInput.text
    property int selectedIndex: -1

    readonly property bool visible: clipboardWindow.visible
    readonly property var clipboard: Services.ClipboardService
    readonly property var filteredItems: ClipboardModel.filterItems(clipboard.items, query)

    function preferredScreen() {
        var workspaces = Services.NiriService.workspaces;
        for (let index = 0; index < workspaces.length; index += 1) {
            if (workspaces[index].is_focused === true && workspaces[index].output) {
                for (let screenIndex = 0; screenIndex < Quickshell.screens.length; screenIndex += 1) {
                    if (Quickshell.screens[screenIndex].name === workspaces[index].output) {
                        return Quickshell.screens[screenIndex];
                    }
                }
            }
        }
        for (let screenIndex = 0; screenIndex < Quickshell.screens.length; screenIndex += 1) {
            if (Quickshell.screens[screenIndex].name === Shell.ShellConfig.dockOutput) {
                return Quickshell.screens[screenIndex];
            }
        }
        return Quickshell.screens.length > 0 ? Quickshell.screens[0] : null;
    }

    function focusSearchWhenMapped(): void {
        if (!root.opened || !clipboardWindow.backingWindowVisible) {
            return;
        }
        Qt.callLater(function () {
            if (root.opened && clipboardWindow.backingWindowVisible) {
                searchInput.forceActiveFocus();
            }
        });
    }

    function openAt(item, screen, inset) {
        var targetScreen = screen || root.preferredScreen();
        if (targetScreen === null) {
            return;
        }
        anchorItem = item || null;
        selectedScreen = targetScreen;
        topInset = Math.max(0, Number(inset) || 56);
        query = "";
        coordinatorToken = Services.PopupCoordinator.open("clipboard", root, targetScreen);
        opened = true;
        Services.PopupCoordinator.markOpen(root, coordinatorToken);
        clipboard.refresh();
        resetSelection();
        focusSearchWhenMapped();
    }

    function toggleAt(item, screen, inset) {
        var targetScreen = screen || root.preferredScreen();
        if (opened && (anchorItem === item || anchorItem === null || item === null) && selectedScreen === targetScreen) {
            dismiss();
            return;
        }
        openAt(item, targetScreen, inset);
    }

    function dismiss() {
        var closingToken = coordinatorToken;
        if (closingToken !== 0) {
            Services.PopupCoordinator.beginClose(root, closingToken);
        }
        opened = false;
        if (closingToken !== 0) {
            Services.PopupCoordinator.finishClose(root, closingToken);
            if (coordinatorToken === closingToken) {
                coordinatorToken = 0;
            }
        }
    }

    function closeFromCoordinator(token, reason) {
        void reason;
        if (token === coordinatorToken) {
            dismiss();
        }
    }

    function resetSelection() {
        if (filteredItems.length === 0) {
            selectedIndex = -1;
            return;
        }
        if (selectedIndex < 0 || selectedIndex >= filteredItems.length) {
            selectedIndex = 0;
        }
        Qt.callLater(function () {
            if (selectedIndex >= 0 && selectedIndex < filteredItems.length) {
                historyList.positionViewAtIndex(selectedIndex, ListView.Contain);
            }
        });
    }

    function moveSelection(delta) {
        selectedIndex = ClipboardModel.moveSelection(selectedIndex, delta, filteredItems.length);
        if (selectedIndex >= 0) {
            historyList.positionViewAtIndex(selectedIndex, ListView.Contain);
        }
    }

    function selectBoundary(last) {
        selectedIndex = filteredItems.length === 0 ? -1 : (last ? filteredItems.length - 1 : 0);
        if (selectedIndex >= 0) {
            historyList.positionViewAtIndex(selectedIndex, ListView.Contain);
        }
    }

    function applySelected() {
        if (selectedIndex < 0 || selectedIndex >= filteredItems.length) {
            return;
        }
        clipboard.select(filteredItems[selectedIndex].id);
    }

    function removeSelected() {
        if (selectedIndex < 0 || selectedIndex >= filteredItems.length) {
            return;
        }
        clipboard.remove(filteredItems[selectedIndex].id);
    }

    function handleKey(event) {
        if (event.key === Qt.Key_Escape) {
            root.dismiss();
            event.accepted = true;
        } else if (event.key === Qt.Key_Down) {
            root.moveSelection(1);
            event.accepted = true;
        } else if (event.key === Qt.Key_Up) {
            root.moveSelection(-1);
            event.accepted = true;
        } else if (event.key === Qt.Key_PageDown) {
            root.moveSelection(6);
            event.accepted = true;
        } else if (event.key === Qt.Key_PageUp) {
            root.moveSelection(-6);
            event.accepted = true;
        } else if (event.key === Qt.Key_Home && (event.modifiers & Qt.ControlModifier)) {
            root.selectBoundary(false);
            event.accepted = true;
        } else if (event.key === Qt.Key_End && (event.modifiers & Qt.ControlModifier)) {
            root.selectBoundary(true);
            event.accepted = true;
        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            root.applySelected();
            event.accepted = true;
        } else if (event.key === Qt.Key_Delete && (event.modifiers & Qt.ShiftModifier)) {
            root.removeSelected();
            event.accepted = true;
        }
    }

    onFilteredItemsChanged: resetSelection()

    onSelectedScreenChanged: {
        if (opened && selectedScreen === null) {
            dismiss();
        }
    }

    Connections {
        target: Services.ClipboardService

        function onSelectionApplied(entryId) {
            void entryId;
            if (root.opened) {
                root.dismiss();
            }
        }
    }

    Component.onDestruction: Services.PopupCoordinator.ownerDestroyed(root)

    PanelWindow { // qmllint disable uncreatable-type
        id: clipboardWindow

        screen: root.selectedScreen
        visible: root.opened && root.selectedScreen !== null
        onBackingWindowVisibleChanged: root.focusSearchWhenMapped()
        color: "transparent"
        exclusiveZone: 0
        exclusionMode: ExclusionMode.Ignore
        focusable: true
        aboveWindows: true
        anchors {
            top: true
            bottom: true
            left: true
            right: true
        }
        WlrLayershell.namespace: "funforgiven:clipboard"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: root.opened ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

        // Leave the bar outside the input region so a bar click reaches its
        // button directly instead of only dismissing this popup.
        mask: Region {
            item: outsideClickArea
        }

        MouseArea {
            id: outsideClickArea

            y: root.topInset
            width: clipboardWindow.width
            height: Math.max(0, clipboardWindow.height - y - Services.PopupCoordinator.reservedBottom(root.selectedScreen))
            acceptedButtons: Qt.AllButtons
            onPressed: root.dismiss()

            Shortcut {
                sequence: "Escape"
                enabled: root.opened
                onActivated: root.dismiss()
            }
        }

        Components.Surface {
            id: surface

            readonly property real availableHeight: Math.max(1, clipboardWindow.height - root.topInset - Services.PopupCoordinator.reservedBottom(root.selectedScreen) - Shell.Theme.spacingLarge * 2)

            width: Math.min(480, Math.max(1, clipboardWindow.width - Shell.Theme.spacingLarge * 2))
            height: Math.min(620, availableHeight)
            x: Math.max(Shell.Theme.spacingLarge, clipboardWindow.width - width - Shell.Theme.spacingLarge)
            y: root.topInset + Shell.Theme.spacingXSmall
            elevated: true
            revealed: root.opened
            revealOrigin: Item.TopRight
            radius: Shell.Theme.radiusLarge
            outlineColor: Shell.Theme.outlineStrong

            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.AllButtons
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Shell.Theme.spacingLarge
                spacing: Shell.Theme.spacingMedium

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Shell.Theme.spacingMedium

                    Components.SemanticIcon {
                        source: Quickshell.iconPath("edit-paste-symbolic", "edit-paste")
                        Layout.preferredWidth: Shell.Theme.iconLargeSize
                        Layout.preferredHeight: Shell.Theme.iconLargeSize
                        active: root.clipboard.items.length > 0
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2

                        Text {
                            text: "Clipboard"
                            color: Shell.Theme.primaryText
                            font.family: Shell.Theme.sansFont
                            font.pixelSize: Shell.Theme.titleFontSize
                            font.weight: Font.DemiBold
                        }

                        Text {
                            text: root.clipboard.loading ? "Loading…" : (root.clipboard.items.length === 0 ? "Empty · clears on logout" : (root.clipboard.items.length === 1 ? "1 item · Shift+Del removes" : root.clipboard.items.length + " items · Shift+Del removes"))
                            color: Shell.Theme.secondaryText
                            font.family: Shell.Theme.sansFont
                            font.pixelSize: Shell.Theme.captionFontSize
                        }
                    }

                    Components.ActionButton {
                        text: "Clear all"
                        compact: true
                        variant: "danger"
                        enabled: root.clipboard.items.length > 0 && !root.clipboard.busy
                        onClicked: root.clipboard.wipe()
                    }
                }

                Rectangle {
                    id: searchBox

                    Layout.fillWidth: true
                    implicitHeight: Shell.Theme.controlLargeSize
                    radius: height / 2
                    color: searchInput.activeFocus ? Shell.Theme.selectedSurface : Shell.Theme.baseSurface
                    border.width: searchInput.activeFocus ? Shell.Theme.focusRingWidth : Shell.Theme.outlineWidth
                    border.color: searchInput.activeFocus ? Shell.Theme.systemAccent : Shell.Theme.outlineStrong

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Shell.Theme.spacingMedium
                        anchors.rightMargin: Shell.Theme.spacingXSmall
                        spacing: Shell.Theme.spacingSmall

                        Components.SemanticIcon {
                            Layout.preferredWidth: Shell.Theme.iconMediumSize
                            Layout.preferredHeight: Shell.Theme.iconMediumSize
                            source: Quickshell.iconPath("system-search-symbolic", "edit-find-symbolic")
                            active: searchInput.activeFocus
                            muted: !searchInput.activeFocus
                            Accessible.ignored: true
                        }

                        TextInput {
                            id: searchInput

                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            color: Shell.Theme.primaryText
                            selectionColor: Shell.Theme.systemAccent
                            selectedTextColor: Shell.Theme.accentText
                            clip: true
                            verticalAlignment: TextInput.AlignVCenter
                            font.family: Shell.Theme.sansFont
                            font.pixelSize: Shell.Theme.bodyFontSize
                            activeFocusOnTab: true

                            Accessible.name: "Search clipboard history"
                            Accessible.role: Accessible.EditableText

                            Keys.priority: Keys.BeforeItem
                            Keys.onPressed: event => root.handleKey(event)

                            Text {
                                anchors.fill: parent
                                visible: searchInput.text.length === 0
                                text: "Filter clipboard…"
                                color: Shell.Theme.secondaryText
                                verticalAlignment: Text.AlignVCenter
                                font: searchInput.font
                            }
                        }

                        Components.IconButton {
                            visible: searchInput.text.length > 0
                            enabled: visible
                            Layout.preferredWidth: Shell.Theme.controlCompactSize
                            Layout.preferredHeight: Shell.Theme.controlCompactSize
                            iconSource: Quickshell.iconPath("edit-clear-symbolic", "edit-clear")
                            accessibleName: "Clear filter"
                            tooltipText: "Clear filter"
                            onClicked: {
                                searchInput.text = "";
                                searchInput.forceActiveFocus();
                            }
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    visible: root.clipboard.error.length > 0
                    implicitHeight: visible ? errorLabel.implicitHeight + Shell.Theme.spacingSmall * 2 : 0
                    radius: Shell.Theme.radiusSmall
                    color: Shell.Theme.errorSurface
                    border.width: Shell.Theme.outlineWidth
                    border.color: Shell.Theme.error

                    Text {
                        id: errorLabel

                        anchors.fill: parent
                        anchors.margins: Shell.Theme.spacingSmall
                        text: root.clipboard.error
                        color: Shell.Theme.errorText
                        wrapMode: Text.Wrap
                        font.family: Shell.Theme.sansFont
                        font.pixelSize: Shell.Theme.captionFontSize
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: Shell.Theme.radiusMedium
                    color: Shell.Theme.baseSurface
                    border.width: Shell.Theme.outlineWidth
                    border.color: Shell.Theme.outline
                    clip: true

                    ListView {
                        id: historyList

                        anchors.fill: parent
                        anchors.margins: Shell.Theme.spacingSmall
                        model: root.filteredItems
                        currentIndex: root.selectedIndex
                        spacing: Shell.Theme.spacingXSmall
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        interactive: true
                        keyNavigationEnabled: false

                        delegate: Rectangle {
                            id: itemRow

                            required property var modelData
                            required property int index

                            readonly property bool selected: index === root.selectedIndex
                            readonly property bool hovered: rowMouse.containsMouse

                            width: ListView.view ? ListView.view.width : 0
                            height: modelData.isImage ? 84 : 62
                            radius: Shell.Theme.radiusSmall
                            color: selected ? Shell.Theme.selectedSurface : (hovered ? Shell.Theme.hoverSurface : Shell.Theme.raisedSurface)
                            border.width: selected ? Shell.Theme.focusRingWidth : Shell.Theme.outlineWidth
                            border.color: selected ? Shell.Theme.systemAccent : Shell.Theme.outline

                            MouseArea {
                                id: rowMouse

                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onEntered: root.selectedIndex = itemRow.index
                                onClicked: root.clipboard.select(itemRow.modelData.id)
                            }

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: Shell.Theme.spacingMedium
                                anchors.rightMargin: Shell.Theme.spacingSmall
                                anchors.topMargin: Shell.Theme.spacingSmall
                                anchors.bottomMargin: Shell.Theme.spacingSmall
                                spacing: Shell.Theme.spacingMedium

                                Rectangle {
                                    visible: itemRow.modelData.isImage
                                    Layout.preferredWidth: 88
                                    Layout.fillHeight: true
                                    radius: Shell.Theme.radiusXSmall
                                    color: Shell.Theme.elevatedSurface
                                    border.width: Shell.Theme.outlineWidth
                                    border.color: Shell.Theme.outline
                                    clip: true

                                    Image {
                                        anchors.fill: parent
                                        source: itemRow.modelData.thumbnailPath.length > 0 ? ("file://" + itemRow.modelData.thumbnailPath) : ""
                                        fillMode: Image.PreserveAspectCrop
                                        asynchronous: true
                                        cache: false
                                        smooth: true
                                    }

                                    Components.SemanticIcon {
                                        anchors.centerIn: parent
                                        visible: itemRow.modelData.thumbnailPath.length === 0
                                        width: Shell.Theme.iconLargeSize
                                        height: Shell.Theme.iconLargeSize
                                        source: Quickshell.iconPath("image-x-generic-symbolic", "image-x-generic")
                                        muted: true
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    spacing: 2

                                    Text {
                                        Layout.fillWidth: true
                                        text: itemRow.modelData.isImage ? "Image" : itemRow.modelData.preview
                                        color: Shell.Theme.primaryText
                                        maximumLineCount: itemRow.modelData.isImage ? 1 : 2
                                        wrapMode: Text.WrapAnywhere
                                        elide: Text.ElideRight
                                        font.family: Shell.Theme.sansFont
                                        font.pixelSize: Shell.Theme.bodyFontSize
                                        font.weight: itemRow.modelData.isImage ? Font.DemiBold : Font.Normal
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        visible: itemRow.modelData.isImage
                                        text: ClipboardModel.formatSubtitle(itemRow.modelData)
                                        color: Shell.Theme.secondaryText
                                        elide: Text.ElideRight
                                        font.family: Shell.Theme.sansFont
                                        font.pixelSize: Shell.Theme.captionFontSize
                                    }
                                }

                                Components.IconButton {
                                    Layout.preferredWidth: Shell.Theme.controlCompactSize
                                    Layout.preferredHeight: Shell.Theme.controlCompactSize
                                    activeFocusOnTab: false
                                    iconSource: Quickshell.iconPath("edit-delete-symbolic", "user-trash-symbolic")
                                    accessibleName: "Delete clipboard entry"
                                    tooltipText: "Delete"
                                    destructive: true
                                    enabled: !root.clipboard.busy
                                    onClicked: button => {
                                        if (button === Qt.LeftButton) {
                                            root.clipboard.remove(itemRow.modelData.id);
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Column {
                        anchors.centerIn: parent
                        visible: root.filteredItems.length === 0 && !root.clipboard.loading
                        width: Math.min(parent.width - Shell.Theme.spacingLarge * 2, 320)
                        spacing: Shell.Theme.spacingSmall

                        Components.SemanticIcon {
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: 32
                            height: 32
                            source: Quickshell.iconPath("edit-paste-symbolic", "edit-paste")
                            muted: true
                            Accessible.ignored: true
                        }

                        Text {
                            width: parent.width
                            text: root.query.length === 0 ? "Clipboard history is empty" : "No matching entries"
                            color: Shell.Theme.primaryText
                            horizontalAlignment: Text.AlignHCenter
                            font.family: Shell.Theme.sansFont
                            font.pixelSize: Shell.Theme.bodyFontSize
                            font.weight: Font.DemiBold
                        }

                        Text {
                            width: parent.width
                            text: root.query.length === 0 ? "Copied text and images appear here. Passwords from 1Password are skipped." : "Try a different filter."
                            color: Shell.Theme.secondaryText
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.Wrap
                            font.family: Shell.Theme.sansFont
                            font.pixelSize: Shell.Theme.captionFontSize
                        }
                    }
                }
            }
        }
    }
}
