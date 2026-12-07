const test = require("node:test");
const assert = require("node:assert/strict");
const ClipboardModel = require("../clipboard/ClipboardModel.js");

test("normalizeItems deduplicates IDs and normalizes metadata", () => {
    const items = ClipboardModel.normalizeItems([
        { id: "10", preview: "hello world", isImage: false },
        { id: "10", preview: "duplicate", isImage: false },
        {
            id: "11",
            preview: "[[ binary data 64 KiB png 1920x1080 ]]",
            isImage: true,
            format: "PNG",
            dimensions: "1920x1080",
            sizeLabel: "64 KiB",
            thumbnailPath: "/run/user/1000/cliphist/thumbs/11.png"
        },
        { id: "", preview: "invalid" }
    ]);

    assert.equal(items.length, 2);
    assert.equal(items[0].id, "10");
    assert.equal(items[1].isImage, true);
    assert.equal(ClipboardModel.formatSubtitle(items[0]), "Text");
    assert.equal(ClipboardModel.formatSubtitle(items[1]), "PNG · 1920x1080 · 64 KiB");
});

test("filterItems matches multi-token queries across text and image metadata", () => {
    const items = [
        { id: "1", preview: "nixos-rebuild switch --flake ~/dev/infra", isImage: false },
        {
            id: "2",
            preview: "[[ binary data 142 KiB png 3840x2160 ]]",
            isImage: true,
            format: "PNG",
            dimensions: "3840x2160",
            sizeLabel: "142 KiB"
        }
    ];

    assert.deepEqual(
        ClipboardModel.filterItems(items, "flake switch").map(item => item.id),
        ["1"]
    );
    assert.deepEqual(
        ClipboardModel.filterItems(items, "image 3840").map(item => item.id),
        ["2"]
    );
    assert.equal(ClipboardModel.filterItems(items, "missing").length, 0);
});

test("moveSelection wraps within bounds", () => {
    assert.equal(ClipboardModel.moveSelection(-1, 1, 3), 0);
    assert.equal(ClipboardModel.moveSelection(0, -1, 3), 2);
    assert.equal(ClipboardModel.moveSelection(2, 1, 3), 0);
    assert.equal(ClipboardModel.moveSelection(0, 1, 0), -1);
});
