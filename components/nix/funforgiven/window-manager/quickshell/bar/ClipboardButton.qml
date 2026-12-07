import QtQuick
import Quickshell
import "../components" as Components
import "../services" as Services

Components.IconButton {
    id: root

    activeFocusOnTab: false

    signal requested

    iconSource: Quickshell.iconPath("edit-paste-symbolic", "edit-paste")
    accessibleName: "Clipboard history"
    tooltipText: "Clipboard history (Mod+V)"
    attention: Services.ClipboardService.error.length > 0
    onClicked: button => {
        if (button === Qt.LeftButton)
            root.requested();
    }
}
