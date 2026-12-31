<template>
    <div class="search">
        <router-link to="/" class="search-title">
            Akkerboom - search by recording
        </router-link>

        <div
            class="recorder-drop-zone"
            :class="{ 'is-dragging': dragActive }"
            @dragover.prevent="handleAudioDragOver"
            @dragleave="handleAudioDragLeave"
            @drop.prevent="handleAudioDrop"
        >
            <RecorderButton
                ref="recorderButton"
                class="mx-auto my-xl-5 pt-5"
                @clickFileUpload="$refs.fileUpload.click()"
            />

            <p class="drop-hint">
                or drag &amp; drop audio-file
            </p>
        </div>

        <input
            id="audio-upload"
            ref="fileUpload"
            type="file"
            accept="audio/*,.mp3,.wav,.ogg,.oga,.opus,.m4a,.aac,.flac,.wma,.aiff,.aif,.webm,.3gp"
            style="display: none"
            @change="audioFileChanged"
        >

        <v-container>
            <v-row
                wrap
                justify="center"
            >
                <v-col
                    class="mx-5 pt-8 pb-0"
                    sm="6"
                    md="8"
                >
                    <v-text-field
                        v-model="textQuery"
                        label="Search by name"
                        solo
                        @keypress.enter="nameQuery"
                    >
                        <template #append>
                            <v-icon @click="nameQuery">
                                {{ icons.magnify }}
                            </v-icon>
                        </template>
                    </v-text-field>
                </v-col>
            </v-row>
        </v-container>

        <v-container class="tuneProgress">
            <v-progress-linear
                :class="{ Transparent: indexLoaded }"
                indeterminate
                rounded
            />
        </v-container>

        <v-snackbar
            v-model="snackbar"
            class="text-center"
            :timeout="3000"
        >
            {{ snackbarText }}
        </v-snackbar>
    </div>
</template>

<script>
import RecorderButton from '@/components/RecorderButton';
import ffBackend from '@/services/backend';
import audioService from '@/services/audio';
import store from '@/services/store';
import eventBus from '@/eventBus';
import { tuneUrl } from '@/js/tuneUrl';
import {
    mdiMagnify,
    mdiTimerOutline,
    mdiTimerOffOutline,
} from '@mdi/js';

// Erlaubte Origins der Parent-Seiten, die diese Suche einbetten.
const ALLOWED_PARENT_ORIGINS = [
    'https://www.abctransposer.de',
    'https://jensisjensis.github.io',
];

function normalizeNameSearch(value) {
    return String(value || '')
        .toLocaleLowerCase('de')
        .replace(/['’‘ʼ]/g, '')
        .replace(/[æœøßðþđł]/g, (character) => ({
            æ: 'ae',
            œ: 'oe',
            ø: 'o',
            ß: 'ss',
            ð: 'd',
            þ: 'th',
            đ: 'd',
            ł: 'l',
        }[character]))
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '');
}

function escapeRegExp(value) {
    return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/**
 * Vergleicht einen Suchbegriff mit einem Namensfeld.
 *
 * Bei einem einzelnen Buchstaben wird nur nach einer passenden
 * Kennung am Anfang des Namens gesucht: A-1, A1, A-12 usw.
 *
 * Kennungen wie A1 und A-1 gelten als gleich. Eine Kennung muss
 * vollständig abgegrenzt sein, damit A-1 nicht A-10 oder A-11 trifft.
 * Andere Suchbegriffe werden als Teilstring im Namen gesucht.
 */
function matchesNameField(name, query) {
    const normalizedName = normalizeNameSearch(name).trim();
    const normalizedQuery = normalizeNameSearch(query).trim();

    if (!normalizedName || !normalizedQuery) {
        return false;
    }

    // Ein einzelner Buchstabe sucht nur Kennungen am Namensanfang,
    // nicht beliebige Vorkommen dieses Buchstabens im Titel.
    if (/^[a-z]$/.test(normalizedQuery)) {
        const letter = escapeRegExp(normalizedQuery);
        const indexPattern = new RegExp(
            `^${letter}-?\\d+(?=$|[^a-z0-9])`,
        );

        return indexPattern.test(normalizedName);
    }

    // Indexsuche: A-1 und A1 gelten als gleich.
    const codeMatch = normalizedQuery.match(/^([a-z]+)-?(\d+)$/);

    if (codeMatch) {
        const letters = escapeRegExp(codeMatch[1]);
        const digits = escapeRegExp(codeMatch[2]);

        const codePattern = new RegExp(
            `(^|[^a-z0-9])${letters}-?${digits}(?=$|[^a-z0-9])`,
        );

        return codePattern.test(normalizedName);
    }

    return normalizedName.includes(normalizedQuery);
}

/**
 * Gibt die Nummer aus einer am Anfang stehenden Kennung zurück,
 * zum Beispiel 12 aus "A-12 Titel".
 */
function getLeadingIndexNumber(name, letter) {
    const normalizedName = normalizeNameSearch(name).trim();
    const normalizedLetter = normalizeNameSearch(letter).trim();

    if (!/^[a-z]$/.test(normalizedLetter)) {
        return null;
    }

    const escapedLetter = escapeRegExp(normalizedLetter);
    const pattern = new RegExp(
        `^${escapedLetter}-?(\\d+)(?=$|[^a-z0-9])`,
    );
    const match = normalizedName.match(pattern);

    return match ? Number(match[1]) : null;
}

function getResultNames(result) {
    if (!result || typeof result !== 'object') {
        return [];
    }

    const setting =
        result.setting && typeof result.setting === 'object'
            ? result.setting
            : {};

    return [
        result.display_name,
        result.displayName,
        setting.name,
        setting.title,
        ...(Array.isArray(result.aliases) ? result.aliases : []),
    ].filter(
        (name) =>
            typeof name === 'string' &&
            name.trim(),
    );
}

function matchesNameResult(result, query) {
    return getResultNames(result).some((name) =>
        matchesNameField(name, query),
    );
}

export default {
    name: 'SearchView',

    components: {
        RecorderButton,
    },

    data() {
        return {
            snackbar: null,
            snackbarText: null,

            textQuery: '',
            offlineButton: true,
            indexLoaded: store.state.indexLoaded,
            contourQueryStarted: false,
            pendingAbctransposerMessages: [],
            dragActive: false,

            icons: {
                magnify: mdiMagnify,
                timerOutline: mdiTimerOutline,
                timerOffOutline: mdiTimerOffOutline,
            },
        };
    },

    created() {
        eventBus.$emit('parentViewActivated');

        // Den Listener registrieren, bevor Ready-Signale gesendet werden.
        window.addEventListener(
            'message',
            this.handleAbctransposerMessage,
        );

        eventBus.$on('searchError', this.onSearchError);

        if (this.indexLoaded) {
            this.runUrlContourQuery();
        } else {
            eventBus.$on('indexLoaded', this.onIndexLoaded);
        }

        if (window.parent !== window) {
            ALLOWED_PARENT_ORIGINS.forEach((origin) => {
                // Bestehendes Ready-Signal für die Kontursuche.
                window.parent.postMessage(
                    {
                        type: 'folkwiki:ready-for-abctransposer-search',
                    },
                    origin,
                );

                // Quellenspezifisches Ready-Signal für den Parent.
                window.parent.postMessage(
                    {
                        type: 'akkerboom:ready-for-search',
                    },
                    origin,
                );
            });
        }
    },

    beforeDestroy() {
        window.removeEventListener(
            'message',
            this.handleAbctransposerMessage,
        );

        eventBus.$off('indexLoaded', this.onIndexLoaded);
        eventBus.$off('searchError', this.onSearchError);
    },

    methods: {
        onIndexLoaded() {
            this.indexLoaded = true;
            eventBus.$off('indexLoaded', this.onIndexLoaded);

            const pendingMessages =
                this.pendingAbctransposerMessages.slice();

            this.pendingAbctransposerMessages = [];

            pendingMessages.forEach((request) => {
                if (request.type === 'name') {
                    this.runAbctransposerNameQuery(request);
                } else {
                    this.runAbctransposerContourQuery(request);
                }
            });

            // Die bestehende URL-basierte Kontursuche beibehalten.
            this.runUrlContourQuery();
        },

        onSearchError(errorMsg) {
            this.snackbar = true;
            this.snackbarText = errorMsg || 'An error occurred';
        },

        handleAbctransposerMessage(event) {
            if (!ALLOWED_PARENT_ORIGINS.includes(event.origin)) {
                return;
            }

            // Nur Nachrichten des einbettenden Fensters akzeptieren.
            if (event.source !== window.parent) {
                return;
            }

            const message = event.data;

            if (!message || typeof message !== 'object') {
                return;
            }

            if (
                typeof message.requestId !== 'string' ||
                !message.requestId
            ) {
                return;
            }

            let request;

            if (message.type === 'abctransposer:search') {
                if (
                    typeof message.contour !== 'string' ||
                    !message.contour.trim()
                ) {
                    return;
                }

                request = {
                    type: 'contour',
                    requestId: message.requestId,
                    contour: message.contour.trim(),
                    origin: event.origin,
                };
            } else if (message.type === 'akkerboom:name-search') {
                if (
                    typeof message.query !== 'string' ||
                    !message.query.trim()
                ) {
                    return;
                }

                request = {
                    type: 'name',
                    requestId: message.requestId,
                    query: message.query.trim(),
                    origin: event.origin,
                };
            } else {
                return;
            }

            if (!this.indexLoaded) {
                this.pendingAbctransposerMessages.push(request);
                return;
            }

            if (request.type === 'name') {
                this.runAbctransposerNameQuery(request);
            } else {
                this.runAbctransposerContourQuery(request);
            }
        },

        /**
         * Entspricht der Linklogik aus Akkerbooms ResultRow:
         * Eine übergebene URL hat Vorrang, sonst wird tuneUrl()
         * mit der Tune-ID aufgerufen.
         */
        getAkkerboomResultUrl(result) {
            if (!result || typeof result !== 'object') {
                return null;
            }

            const setting =
                result.setting && typeof result.setting === 'object'
                    ? result.setting
                    : {};

            const directUrl =
                result.resultUrl ||
                result.result_url ||
                result.url ||
                result.externalUrl ||
                result.external_url ||
                result.pageUrl ||
                result.page_url ||
                setting.url ||
                setting.externalUrl ||
                setting.external_url ||
                setting.pageUrl ||
                setting.page_url;

            if (typeof directUrl === 'string' && directUrl.trim()) {
                return directUrl.trim();
            }

            const tuneID =
                result.settingID ||
                result.setting_id ||
                setting.tune_id ||
                null;

            if (tuneID === null || tuneID === '') {
                return null;
            }

            return tuneUrl(String(tuneID));
        },

        async runAbctransposerContourQuery(request) {
            try {
                const backendResults =
                    await ffBackend.runTranscriptionQuery(
                        request.contour,
                    );

                const results = (
                    Array.isArray(backendResults)
                        ? backendResults
                        : []
                ).map((result) => {
                    const url = this.getAkkerboomResultUrl(result);

                    return {
                        ...result,
                        source: 'akkerboom',
                        ...(url ? { url } : {}),
                    };
                });

                window.parent.postMessage(
                    {
                        type: 'abctransposer:results',
                        requestId: request.requestId,
                        results,
                    },
                    request.origin,
                );
            } catch (error) {
                window.parent.postMessage(
                    {
                        type: 'abctransposer:error',
                        requestId: request.requestId,
                        error: error && error.message
                            ? error.message
                            : 'Akkerboom contour search failed',
                    },
                    request.origin,
                );
            }
        },

        async runAbctransposerNameQuery(request) {
            try {
                const backendResults =
                    await ffBackend.runNameQuery(request.query);

                const results = (
                    Array.isArray(backendResults)
                        ? backendResults
                        : []
                )
                    .filter((result) =>
                        matchesNameResult(result, request.query),
                    )
                    .map((result) => {
                        const url = this.getAkkerboomResultUrl(result);

                        return {
                            ...result,
                            source: 'akkerboom',
                            ...(url ? { url } : {}),
                        };
                    });

                if (/^[a-z]$/i.test(request.query)) {
                    results.sort((a, b) => {
                        const aNames = getResultNames(a);
                        const bNames = getResultNames(b);
                        const aNumber = aNames
                            .map((name) =>
                                getLeadingIndexNumber(
                                    name,
                                    request.query,
                                ),
                            )
                            .find((number) => number !== null);
                        const bNumber = bNames
                            .map((name) =>
                                getLeadingIndexNumber(
                                    name,
                                    request.query,
                                ),
                            )
                            .find((number) => number !== null);

                        return (aNumber ?? Infinity) -
                            (bNumber ?? Infinity);
                    });
                }

                window.parent.postMessage(
                    {
                        type: 'akkerboom:name-results',
                        requestId: request.requestId,
                        results,
                    },
                    request.origin,
                );
            } catch (error) {
                window.parent.postMessage(
                    {
                        type: 'akkerboom:name-error',
                        requestId: request.requestId,
                        error: error && error.message
                            ? error.message
                            : 'Akkerboom name search failed',
                    },
                    request.origin,
                );
            }
        },

        async runUrlContourQuery() {
            if (!this.indexLoaded || this.contourQueryStarted) {
                return;
            }

            const routeContour =
                this.$route &&
                this.$route.query &&
                this.$route.query.contour;

            const urlContour = new URLSearchParams(window.location.search)
                .get('contour');

            const contourValue = Array.isArray(routeContour)
                ? routeContour[0]
                : routeContour;

            const contour = String(
                contourValue || urlContour || '',
            ).trim();

            if (!contour) {
                return;
            }

            this.contourQueryStarted = true;

            try {
                const results = await ffBackend.runTranscriptionQuery(
                    contour,
                );

                store.state.lastSearchType = 'contour';
                store.state.lastNameQuery = '';
                store.state.lastContour = contour;
                store.state.lastResults = results;

                this.$router.push({ name: 'results' });
                eventBus.$emit('childViewActivated');
            } catch (error) {
                console.error(error);
                this.snackbar = true;
                this.snackbarText =
                    error.message || 'The contour search failed';
            }
        },

        /**
         * Holt den tatsächlichen Namenswert eines Suchtreffers.
         * Aliase werden bei der lokalen Suche nicht verwendet.
         */
        getResultName(result) {
            if (!result || typeof result !== 'object') {
                return '';
            }

            const setting =
                result.setting && typeof result.setting === 'object'
                    ? result.setting
                    : {};

            return (
                result.display_name ||
                result.displayName ||
                setting.name ||
                setting.title ||
                ''
            );
        },

        async nameQuery() {
            const query = this.textQuery.trim();

            if (!query) {
                this.snackbar = true;
                this.snackbarText = 'Please enter a search term';
                return;
            }

            try {
                const results = await ffBackend.runNameQuery(query);
                const allResults = Array.isArray(results)
                    ? results
                    : [];

                const exactNameResults = allResults.filter((result) =>
                    matchesNameField(this.getResultName(result), query),
                );

                if (/^[a-z]$/i.test(query)) {
                    exactNameResults.sort((a, b) => {
                        const aNumber = getLeadingIndexNumber(
                            this.getResultName(a),
                            query,
                        );
                        const bNumber = getLeadingIndexNumber(
                            this.getResultName(b),
                            query,
                        );

                        return (aNumber ?? Infinity) -
                            (bNumber ?? Infinity);
                    });
                }

                store.state.lastSearchType = 'name';
                store.state.lastNameQuery = query;
                store.state.lastContour = null;
                store.state.lastResults = exactNameResults;

                this.$router.push({ name: 'results' });
                eventBus.$emit('childViewActivated');

                if (!exactNameResults.length) {
                    this.snackbar = true;
                    this.snackbarText =
                        `No exact name match found for "${query}"`;
                }
            } catch (error) {
                console.error('[Name search] failed:', error);
                this.snackbar = true;
                this.snackbarText =
                    error.message || 'The name search failed';
            }
        },

        placeholderMethod() {
            console.debug('placeholder action');
        },

        advancedMode(mode) {
            store.userSettings.advancedMode = mode;
        },

        handleAudioDragOver() {
            this.dragActive = true;
        },

        handleAudioDragLeave(event) {
            // Verhindert, dass der Drop-Hinweis beim Wechsel zwischen
            // Elementen innerhalb des Drop-Bereichs kurz verschwindet.
            const nextElement = event.relatedTarget;

            if (
                nextElement &&
                event.currentTarget.contains(nextElement)
            ) {
                return;
            }

            this.dragActive = false;
        },

        async handleAudioDrop(event) {
            this.dragActive = false;

            const files =
                event.dataTransfer &&
                event.dataTransfer.files;

            const file = files && files.length
                ? files[0]
                : null;

            if (!file) {
                return;
            }

            const audioExtensions =
                /\.(mp3|wav|ogg|oga|opus|m4a|aac|flac|wma|aiff|aif|webm|3gp)$/i;

            const isAudioFile =
                (
                    typeof file.type === 'string' &&
                    file.type.startsWith('audio/')
                ) ||
                audioExtensions.test(file.name || '');

            if (!isAudioFile) {
                this.snackbar = true;
                this.snackbarText =
                    'Please drop an audio file, such as an MP3 or WAV.';
                return;
            }

            await this.processAudioFile(file);
        },

        async audioFileChanged(event) {
            const file =
                event.target &&
                event.target.files &&
                event.target.files[0];

            // Ermöglicht, dieselbe Datei später erneut auszuwählen.
            if (event.target) {
                event.target.value = '';
            }

            if (!file) {
                return;
            }

            await this.processAudioFile(file);
        },

        async processAudioFile(file) {
            let audioUrl = null;

            try {
                store.setSearchState(store.searchStates.WORKING);

                console.time('file-upload');

                audioUrl = URL.createObjectURL(file);

                const audioData =
                    await audioService.urlToTimeDomainData(audioUrl);

                console.timeEnd('file-upload');

                console.time('feed-pcm-signal');

                await ffBackend.feedEntirePCMSignal(audioData);

                console.timeEnd('feed-pcm-signal');

                await ffBackend.submitFilledBuffer();

                // Für Datei-Uploads wird bei deaktiviertem Advanced-Modus
                // nur der bestbewertete Treffer auf der Ergebnisseite gezeigt.
                if (
                    !store.userSettings.advancedMode &&
                    Array.isArray(store.state.lastResults)
                ) {
                    store.state.lastResults =
                        store.state.lastResults.slice(0, 1);
                }
            } catch (error) {
                console.error(error);
                this.snackbar = true;
                this.snackbarText =
                    error.message ||
                    'The audio file could not be processed.';
            } finally {
                if (audioUrl) {
                    URL.revokeObjectURL(audioUrl);
                }

                store.setSearchState(store.searchStates.READY);
            }
        },
    },
};
</script>

<style scoped>
.search-title {
    display: block;
    margin: 20px auto 0;
    text-align: center;
    font-size: 1.5rem;
    font-weight: bold;
    color: inherit;
    text-decoration: none;
}

.recorder-drop-zone {
    position: relative;
    margin: 0 auto;
    padding: 0.5rem;
    border: 2px dashed transparent;
    border-radius: 12px;
    transition:
        background-color 0.2s ease,
        border-color 0.2s ease;
}

.recorder-drop-zone.is-dragging {
    border-color: #d4135b;
    background-color: rgba(212, 19, 91, 0.08);
}

.drop-hint {
    margin: 10px 0 1rem;
    text-align: center;
    color: #666;
    font-size: 0.9rem;
    pointer-events: none;
}

.tuneProgress {
    max-width: 50%;
    opacity: 1;
}

.Transparent {
    opacity: 0;
}

.noFlexGrow {
    flex-grow: 0;
}
</style>
