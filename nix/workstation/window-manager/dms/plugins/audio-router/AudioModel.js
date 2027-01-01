.pragma library

function owns(object, key) {
    return object !== null
        && typeof object === "object"
        && Object.prototype.hasOwnProperty.call(object, key);
}

function prop(properties, key) {
    return properties && owns(properties, key) ? properties[key] : null;
}

function text(input) {
    return input === null || input === undefined ? "" : String(input).trim();
}

function present(input) {
    return text(input) !== "";
}

function isTrue(input) {
    if (input === true || input === 1)
        return true;
    const normalized = text(input).toLowerCase();
    return normalized === "true" || normalized === "yes" || normalized === "1";
}

function sameId(left, right) {
    return left !== null && left !== undefined
        && right !== null && right !== undefined
        && String(left) === String(right);
}

function serial(node) {
    return node ? prop(node.properties, "object.serial") : null;
}

function canonicalGlobalId(input) {
    const raw = text(input);
    if (!/^(0|[1-9][0-9]*)$/.test(raw))
        return null;
    const number = Number(raw);
    return Number.isSafeInteger(number) && number <= 4294967294 ? raw : null;
}

function stableNameIsUnique(node, nodes) {
    const name = text(node && node.name);
    const matches = nodes.filter(candidate =>
        candidate && (text(candidate.name) === name || text(prop(candidate.properties, "object.path")) === name)
    );
    return matches.length === 1 && matches[0] === node;
}

function isPhysicalSource(node, audioSourceType, nodes) {
    if (!node)
        return false;
    const properties = node.properties || {};
    const name = text(node.name);
    const classified = node.type === audioSourceType
        || (node.isSink === false && text(prop(properties, "media.class")) === "Audio/Source");
    if (!classified
            || text(prop(properties, "media.class")) !== "Audio/Source"
            || !present(name)
            || isFinite(Number(name))
            || canonicalGlobalId(prop(properties, "device.id")) === null
            || isTrue(prop(properties, "node.virtual"))
            || isTrue(prop(properties, "wireplumber.is-virtual"))
            || isTrue(prop(properties, "wireplumber.is-fallback"))
            || isTrue(prop(properties, "bluez5.loopback"))
            || isTrue(prop(properties, "stream.monitor"))
            || isTrue(prop(properties, "node.monitor"))
            || owns(properties, "node.link-group")
            || owns(properties, "filter.smart")
            || owns(properties, "filter.smart.name")
            || owns(properties, "filter.smart.target")
            || /(?:^|[._-])monitor(?:$|[._-])/i.test(name)) {
        return false;
    }
    return present(serial(node)) && stableNameIsUnique(node, nodes);
}

function isNodeAvailable(node) {
    const properties = node && node.properties;
    return node !== null && node !== undefined
        && node.ready !== false
        && node.routeAvailable !== false
        && !isTrue(prop(properties, "node.disabled"))
        && !isTrue(prop(properties, "device.disabled"));
}

function isPlaybackStream(node, playbackType) {
    if (!node)
        return false;
    const properties = node.properties || {};
    const classified = node.isStream === true || node.type === playbackType;
    if (!classified || text(prop(properties, "media.class")) !== "Stream/Output/Audio")
        return false;
    const hasIdentity = present(prop(properties, "application.id"))
        || present(prop(properties, "application.name"))
        || present(prop(properties, "application.process.binary"))
        || present(prop(properties, "client.name"));
    if (!hasIdentity)
        return false;
    const kind = text(prop(properties, "funforgiven.audio.kind"));
    if (kind === "bridge" || kind === "sink")
        return false;
    if (isTrue(prop(properties, "stream.monitor"))
            || isTrue(prop(properties, "node.monitor"))
            || /(?:^|[._-])monitor(?:$|[._-])/i.test(text(node.name))) {
        return false;
    }
    return present(serial(node));
}

function persistentIdentity(node) {
    const properties = node && node.properties;
    if (prop(properties, "media.role") === "Notification")
        return "Output/Audio:media.role:Notification";
    const keys = ["application.id", "application.name", "media.name", "node.name"];
    for (let i = 0; i < keys.length; i += 1) {
        const candidate = prop(properties, keys[i]);
        if (candidate !== null && candidate !== undefined && candidate !== false && present(candidate))
            return "Output/Audio:" + keys[i] + ":" + String(candidate);
    }
    return "Output/Audio:object.serial:" + text(serial(node) || node.id);
}

function displayLabel(node) {
    const properties = node.properties || {};
    const candidates = [
        prop(properties, "application.name"),
        prop(properties, "application.process.binary"),
        prop(properties, "client.name"),
        prop(properties, "media.name"),
        node.description,
        node.name
    ];
    for (let i = 0; i < candidates.length; i += 1) {
        if (present(candidates[i]))
            return text(candidates[i]);
    }
    return "Unknown application";
}

function findChannelSink(definition, nodes) {
    for (let i = 0; i < nodes.length; i += 1) {
        const node = nodes[i];
        const properties = node.properties || {};
        if (node.name === definition.sinkName
                && text(prop(properties, "funforgiven.audio.channel")) === definition.id
                && text(prop(properties, "funforgiven.audio.kind")) === "sink") {
            return node;
        }
    }
    return null;
}

function buildSnapshot(channelDefs, nodes, links, playbackType, sourceType, defaultSourceId) {
    const defs = Array.isArray(channelDefs) ? channelDefs : [];
    const usableLinks = links.filter(link => link && link.usable !== false);
    const channelSinks = defs.map(def => ({
        id: def.id,
        label: def.label,
        sink: findChannelSink(def, nodes)
    }));

    const inputs = nodes
        .filter(node => isPhysicalSource(node, sourceType, nodes))
        .map(node => ({
            node: node.ref || null,
            id: node.id,
            serial: serial(node),
            name: node.name,
            label: text(node.description) || text(node.nickname) || text(node.name),
            available: isNodeAvailable(node)
        }))
        .sort((a, b) => a.label.toLocaleLowerCase().localeCompare(b.label.toLocaleLowerCase()) || Number(a.id) - Number(b.id));

    let defaultInput = null;
    for (let i = 0; i < inputs.length; i += 1) {
        if (sameId(inputs[i].id, defaultSourceId)) {
            defaultInput = inputs[i];
            break;
        }
    }

    const groupsByKey = Object.create(null);
    const streamList = [];
    for (let i = 0; i < nodes.length; i += 1) {
        const node = nodes[i];
        if (!isPlaybackStream(node, playbackType))
            continue;
        let matchedChannel = "";
        for (let l = 0; l < usableLinks.length && !matchedChannel; l += 1) {
            const link = usableLinks[l];
            for (let c = 0; c < channelSinks.length; c += 1) {
                const sink = channelSinks[c].sink;
                if (!sink)
                    continue;
                if ((sameId(link.sourceId, node.id) && sameId(link.targetId, sink.id))
                        || (sameId(link.targetId, node.id) && sameId(link.sourceId, sink.id))) {
                    matchedChannel = channelSinks[c].id;
                    break;
                }
            }
        }
        const key = persistentIdentity(node);
        const ref = {
            id: node.id,
            serial: serial(node),
            channelId: matchedChannel
        };
        streamList.push(ref);
        if (!groupsByKey[key]) {
            groupsByKey[key] = {
                key: key,
                label: displayLabel(node),
                channelId: matchedChannel,
                mixed: false,
                streams: [ref]
            };
        } else {
            const group = groupsByKey[key];
            group.streams.push(ref);
            if (group.channelId !== matchedChannel)
                group.mixed = true;
        }
    }

    const groups = Object.keys(groupsByKey)
        .map(key => groupsByKey[key])
        .sort((a, b) => a.label.toLocaleLowerCase().localeCompare(b.label.toLocaleLowerCase()));

    return {
        channels: channelSinks.map(c => ({ id: c.id, label: c.label, ready: c.sink !== null })),
        inputs: inputs,
        defaultInput: defaultInput,
        groups: groups,
        streams: streamList
    };
}
