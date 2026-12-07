pragma Singleton
pragma ComponentBehavior: Bound

import QtQuick
import Quickshell.Io
import ".." as Shell
import "../clipboard/ClipboardModel.js" as ClipboardModel

QtObject {
    id: root

    property var items: []
    property bool loading: false
    property bool busy: false
    property string error: ""
    property int revision: 0

    signal selectionApplied(string entryId)

    property var _activeProcess: null

    function _run(actionName, args) {
        if (root._activeProcess !== null) {
            return false;
        }
        var controller = Shell.ShellConfig.clipboardController;
        if (!controller || controller.length === 0) {
            root.error = "Clipboard controller is not configured.";
            return false;
        }

        var process = _processComponent.createObject(root, {
            actionName: actionName,
            command: [controller].concat(args),
            running: true
        });
        if (process === null) {
            root.error = "Could not start clipboard helper.";
            return false;
        }

        root._activeProcess = process;
        if (actionName === "list") {
            root.loading = true;
        } else {
            root.busy = true;
        }
        return true;
    }

    function refresh() {
        return root._run("list", ["list"]);
    }

    function select(entryId) {
        var id = String(entryId || "");
        if (id.length === 0) {
            return false;
        }
        return root._run("select", ["select", id]);
    }

    function remove(entryId) {
        var id = String(entryId || "");
        if (id.length === 0) {
            return false;
        }
        return root._run("delete", ["delete", id]);
    }

    function wipe() {
        return root._run("wipe", ["wipe"]);
    }

    function _completeProcess(process, exitCode, startFailed) {
        if (process.completed) {
            return;
        }
        process.completed = true;
        if (root._activeProcess === process) {
            root._activeProcess = null;
        }
        root.loading = false;
        root.busy = false;

        if (startFailed) {
            root.error = "Clipboard helper could not start.";
            process.destroy();
            return;
        }

        var rawOutput = String(process.outputText || "").trim();
        var rawError = String(process.errorText || "").trim();
        try {
            const payload = rawOutput.length > 0 ? JSON.parse(rawOutput) : {};
            if (exitCode !== 0 || payload.ok === false) {
                root.error = String(payload.error || rawError || "Clipboard command failed.");
            } else {
                root.error = "";
                if (Array.isArray(payload.items)) {
                    root.items = ClipboardModel.normalizeItems(payload.items);
                    root.revision += 1;
                }
                if (process.actionName === "select") {
                    root.selectionApplied(String(payload.selectedId || ""));
                }
            }
        } catch (failure) {
            root.error = rawError.length > 0 ? rawError : ("Invalid clipboard response: " + String(failure));
        }

        process.destroy();
    }

    property Component _processComponent: Component {
        Process {
            id: childProcess

            property string actionName: ""
            property alias outputText: outputCollector.text
            property alias errorText: errorCollector.text
            property bool startedSuccessfully: false
            property bool completed: false

            stdout: StdioCollector {
                id: outputCollector
            }
            stderr: StdioCollector {
                id: errorCollector
            }

            onStarted: startedSuccessfully = true

            onRunningChanged: {
                if (!running && !startedSuccessfully && !completed) {
                    Qt.callLater(function () {
                        if (!childProcess.running && !childProcess.startedSuccessfully && !childProcess.completed) {
                            root._completeProcess(childProcess, -1, true);
                        }
                    });
                }
            }

            onExited: function (exitCode) { // qmllint disable signal-handler-parameters
                root._completeProcess(childProcess, exitCode, false);
            }
        }
    }
}
