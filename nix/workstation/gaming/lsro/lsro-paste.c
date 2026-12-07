/* Send text only to the login edit control that had focus when paste started. */
#include <windows.h>
#include <stdio.h>
#include <io.h>
#include <fcntl.h>
#include <wchar.h>

int wmain(int argc, wchar_t **argv)
{
    if (argc != 2) return 1;
    HDESK desktop = OpenDesktopW(argv[1], 0, FALSE, DESKTOP_READOBJECTS | DESKTOP_WRITEOBJECTS);
    if (!desktop || !SetThreadDesktop(desktop)) return 1;

    HWND game = GetForegroundWindow();
    DWORD pid;
    DWORD thread = GetWindowThreadProcessId(game, &pid);
    GUITHREADINFO gui = { .cbSize = sizeof(gui) };
    if (!thread || !GetGUIThreadInfo(thread, &gui) || !IsChild(game, gui.hwndFocus)) return 1;

    wchar_t cls[32], path[MAX_PATH];
    DWORD size = MAX_PATH;
    HANDLE process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
    if (!process) return 1;
    BOOL found = QueryFullProcessImageNameW(process, 0, path, &size);
    CloseHandle(process);
    const wchar_t *name = found ? wcsrchr(path, L'\\') : NULL;
    if (!name || _wcsicmp(name + 1, L"sro_client.exe")) return 1;
    HWND field = gui.hwndFocus;
    if (!GetClassNameW(field, cls, 32) || _wcsicmp(cls, L"Edit")) return 1;

    _setmode(_fileno(stdin), _O_BINARY);
    int lo, hi;
    while ((lo = getchar()) != EOF && (hi = getchar()) != EOF) {
        unsigned int ch = lo | ((unsigned int)hi << 8);
        if (ch < 32 || (ch >= 127 && ch <= 159)) continue;
        if (GetForegroundWindow() != game || !GetGUIThreadInfo(thread, &gui) ||
            gui.hwndFocus != field) return 1;
        if (!SendMessageTimeoutW(field, WM_CHAR, ch, 1, SMTO_ABORTIFHUNG, 500, NULL)) return 1;
    }
    return ferror(stdin) != 0;
}
