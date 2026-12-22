export function tuneUrl(settingId) {
    if (settingId === undefined || settingId === null) {
        return null;
    }

    return 'https://lag-tanz-sh.de/akkerboom/content/Noten/' +
        encodeURIComponent(String(settingId));
}
