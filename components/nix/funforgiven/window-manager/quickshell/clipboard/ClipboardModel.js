function text(value) {
    if (value === null || value === undefined) {
        return "";
    }
    return String(value).trim();
}

function normalizeItem(item) {
    item = item && typeof item === "object" ? item : {};
    var id = text(item.id);
    if (id.length === 0) {
        return null;
    }

    var isImage = item.isImage === true;
    var preview = item.preview === null || item.preview === undefined ? "" : String(item.preview);
    return {
        id: id,
        preview: preview,
        isImage: isImage,
        format: text(item.format),
        sizeLabel: text(item.sizeLabel),
        dimensions: text(item.dimensions),
        thumbnailPath: text(item.thumbnailPath)
    };
}

function normalizeItems(items) {
    items = Array.isArray(items) ? items : [];
    var seen = Object.create(null);
    var normalized = [];

    for (var index = 0; index < items.length; index += 1) {
        var entry = normalizeItem(items[index]);
        if (entry === null || seen[entry.id]) {
            continue;
        }
        seen[entry.id] = true;
        normalized.push(entry);
    }
    return normalized;
}

function formatSubtitle(item) {
    if (!item || !item.isImage) {
        return "Text";
    }
    var parts = [];
    if (item.format.length > 0) {
        parts.push(item.format);
    }
    if (item.dimensions.length > 0) {
        parts.push(item.dimensions);
    }
    if (item.sizeLabel.length > 0) {
        parts.push(item.sizeLabel);
    }
    return parts.length > 0 ? parts.join(" · ") : "Image";
}

function filterItems(items, query) {
    var normalized = normalizeItems(items);
    var foldedQuery = text(query).toLowerCase();
    if (foldedQuery.length === 0) {
        return normalized;
    }

    var tokens = foldedQuery.split(/\s+/).filter(function (token) {
        return token.length > 0;
    });

    return normalized.filter(function (item) {
        var haystack = [
            item.preview,
            item.isImage ? "image" : "text",
            item.format,
            item.dimensions,
            item.sizeLabel
        ].join(" ").toLowerCase();

        for (var index = 0; index < tokens.length; index += 1) {
            if (haystack.indexOf(tokens[index]) < 0) {
                return false;
            }
        }
        return true;
    });
}

function moveSelection(currentIndex, delta, count) {
    count = Number(count);
    delta = Number(delta);
    if (!Number.isSafeInteger(count) || count <= 0 || !Number.isSafeInteger(delta)) {
        return -1;
    }

    currentIndex = Number(currentIndex);
    if (!Number.isSafeInteger(currentIndex) || currentIndex < 0 || currentIndex >= count) {
        currentIndex = delta < 0 ? 0 : -1;
    }
    return ((currentIndex + delta) % count + count) % count;
}

if (typeof module !== "undefined" && module.exports) {
    module.exports = {
        filterItems: filterItems,
        formatSubtitle: formatSubtitle,
        moveSelection: moveSelection,
        normalizeItems: normalizeItems
    };
}
