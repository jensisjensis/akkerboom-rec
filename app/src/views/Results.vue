<template>
    <div>
        <v-container
            :class="{ viewContainerWrapper: lastResults.length > 0 }"
        >
            <h1 class="my-2">
                Results
            </h1>

            <v-list
                v-if="lastResults.length"
                class="resultsTable"
            >
                <ResultRow
                    v-for="(result, index) in displayedResults"
                    :key="getResultKey(result, `local-${index}`)"
                    :setting="result.setting || {}"
                    :display-name="result.display_name || result.displayName || ''"
                    :aliases="Array.isArray(result.aliases) ? result.aliases : []"
                    :setting-i-d="getSettingID(result)"
                    :score="result.score"
                    source="akkerboom"
                />
            </v-list>

            <template v-else>
                <p v-if="lastSearchType === 'name'">
                    No local name matches found for "{{ lastNameQuery }}".
                </p>

                <template v-else>
                    <div
                        v-if="lastContour != null"
                        class="contour-debug"
                    >
                        <strong>Contour (Debug):</strong>
                        <pre>{{ lastContour }}</pre>
                    </div>

                    <p>
                        Record audio to search the melody database.
                    </p>
                </template>
            </template>

            <section
                v-if="externalResults.length || externalSearchError"
                class="external-results"
            >
                <h2 class="my-2">
                    Additional matches from
                    <span class="external-source-name">Abctransposer</span>
                </h2>

                <p
                    v-if="externalSearchError"
                    class="external-error"
                >
                    {{ externalSearchError }}
                </p>

                <v-list
                    v-if="externalResults.length"
                    class="resultsTable"
                >
                    <ResultRow
                        v-for="(result, index) in displayedExternalResults"
                        :key="getResultKey(result, `external-${index}`)"
                        :setting="result.setting || {}"
                        :display-name="result.display_name || result.displayName || ''"
                        :aliases="Array.isArray(result.aliases) ? result.aliases : []"
                        :setting-i-d="getSettingID(result)"
                        :score="result.score"
                        :result-url="getAbctransposerUrl(result)"
                        source="abctransposer"
                    />
                </v-list>
            </section>

            <section
                v-if="
                    folkwikiResults.length ||
                    folkwikiSearchError ||
                    folkwikiNameResults.length ||
                    folkwikiNameSearchError
                "
                class="external-results"
            >
                <h2 class="my-2">
                    Additional matches from
                    <span class="external-source-name">Folkwiki</span>
                </h2>

                <p
                    v-if="folkwikiSearchError"
                    class="external-error"
                >
                    {{ folkwikiSearchError }}
                </p>

                <p
                    v-if="folkwikiNameSearchError"
                    class="external-error"
                >
                    {{ folkwikiNameSearchError }}
                </p>

                <v-list
                    v-if="displayedFolkwikiResults.length"
                    class="resultsTable"
                >
                    <ResultRow
                        v-for="(result, index) in displayedFolkwikiResults"
                        :key="getResultKey(result, `folkwiki-${index}`)"
                        :setting="result.setting || {}"
                        :display-name="result.display_name || result.displayName || ''"
                        :aliases="Array.isArray(result.aliases) ? result.aliases : []"
                        :setting-i-d="getSettingID(result)"
                        :score="result.score"
                        :result-url="getFolkwikiUrl(result)"
                        source="folkwiki"
                    />
                </v-list>
            </section>

            <section
                v-if="spillefolkResults.length || spillefolkSearchError"
                class="external-results"
            >
                <h2 class="my-2">
                    Additional matches from
                    <span class="external-source-name">Spillefolk</span>
                </h2>

                <p
                    v-if="spillefolkSearchError"
                    class="external-error"
                >
                    {{ spillefolkSearchError }}
                </p>

                <v-list
                    v-if="spillefolkResults.length"
                    class="resultsTable"
                >
                    <ResultRow
                        v-for="(result, index) in displayedSpillefolkResults"
                        :key="getResultKey(result, `spillefolk-${index}`)"
                        :setting="getSpillefolkDisplaySetting(result)"
                        :display-name="result.display_name || result.displayName || ''"
                        :aliases="Array.isArray(result.aliases) ? result.aliases : []"
                        :setting-i-d="getSpillefolkDisplaySettingID(result)"
                        :score="result.score"
                        :result-url="getSpillefolkUrl(result)"
                        source="spillefolk"
                    />
                </v-list>
            </section>
        </v-container>

        <iframe
            v-if="!isEmbedded"
            ref="transposerFrame"
            title="Abctransposer search"
            src="https://www.abctransposer.de/mic.html"
            class="hidden-search-frame"
            tabindex="-1"
            aria-hidden="true"
        />

        <iframe
            v-if="!isEmbedded"
            ref="folkwikiFrame"
            title="Folkwiki search"
            src="https://jensisjensis.github.io/folkwiki-rec/"
            class="hidden-search-frame"
            tabindex="-1"
            aria-hidden="true"
        />

        <iframe
            v-if="!isEmbedded"
            ref="spillefolkFrame"
            title="Spillefolk contour search"
            src="https://jensisjensis.github.io/spillefolk-rec/"
            class="hidden-search-frame"
            tabindex="-1"
            aria-hidden="true"
        />
    </div>
</template>

<script>
import ResultRow from '@/components/ResultRow';
import store from '@/services/store';
import { tuneUrl } from '@/js/tuneUrl';

const TRANSPOSER_ORIGIN = 'https://www.abctransposer.de';
const FOLKWIKI_ORIGIN = 'https://jensisjensis.github.io';
const SPILLEFOLK_ORIGIN = 'https://jensisjensis.github.io';
const SPILLEFOLK_TUNE_URL =
    'https://www.spillefolk.dk/nodesamling/visnode.php';

export default {
    name: 'SearchesView',

    components: {
        ResultRow,
    },

    data() {
        return {
            lastResults: Array.isArray(store.state.lastResults)
                ? store.state.lastResults
                : [],
            lastContour: store.state.lastContour,
            lastSearchType: store.state.lastSearchType === 'name'
                ? 'name'
                : 'contour',
            lastNameQuery: typeof store.state.lastNameQuery === 'string'
                ? store.state.lastNameQuery
                : '',

            // Keine zusätzlichen Such-iframes erzeugen, wenn diese App
            // selbst in eine andere Seite eingebettet ist.
            isEmbedded: window.parent !== window,

            // Abctransposer.
            externalResults: [],
            externalSearchError: '',
            transposerReady: false,
            transposerRequestId: null,
            folkwikiResultsReady: false,

            // Folkwiki-Kontursuche.
            folkwikiResults: [],
            folkwikiSearchError: '',
            folkwikiReady: false,
            folkwikiRequestId: null,

            // Folkwiki-Namenssuche.
            folkwikiNameResults: [],
            folkwikiNameSearchError: '',
            folkwikiNameRequestId: null,

            // Spillefolk-Kontursuche.
            spillefolkResults: [],
            spillefolkSearchError: '',
            spillefolkReady: false,
            spillefolkRequestId: null,
        };
    },

    computed: {
        displayedResults() {
            if (this.lastSearchType === 'name') {
                return this.lastResults;
            }

            return this.lastResults.slice(0, 3);
        },

        displayedExternalResults() {
            if (this.lastSearchType === 'name') {
                return this.externalResults;
            }

            return this.externalResults.slice(0, 3);
        },

        displayedFolkwikiResults() {
            if (this.lastSearchType === 'name') {
                return this.folkwikiNameResults;
            }

            return this.folkwikiResults.slice(0, 3);
        },

        displayedSpillefolkResults() {
            return this.spillefolkResults.slice(0, 3);
        },
    },

    watch: {
        lastResults: {
            deep: true,
            handler() {
                if (this.folkwikiResultsReady) {
                    this.sendFolkwikiResultsToIframe();
                }

                this.sendFolkwikiResultsToParent();
            },
        },
    },

    created() {
        window.addEventListener(
            'message',
            this.handleTransposerMessage,
        );

        window.addEventListener(
            'message',
            this.handleFolkwikiMessage,
        );

        window.addEventListener(
            'message',
            this.handleSpillefolkMessage,
        );
    },

    mounted() {
        this.sendFolkwikiResultsToParent();
    },

    beforeDestroy() {
        window.removeEventListener(
            'message',
            this.handleTransposerMessage,
        );

        window.removeEventListener(
            'message',
            this.handleFolkwikiMessage,
        );

        window.removeEventListener(
            'message',
            this.handleSpillefolkMessage,
        );
    },

    methods: {
        getSettingID(result) {
            const setting =
                result && result.setting
                    ? result.setting
                    : {};

            const settingID =
                result && result.settingID !== undefined &&
                result.settingID !== null
                    ? result.settingID
                    : result && result.setting_id !== undefined &&
                      result.setting_id !== null
                        ? result.setting_id
                        : setting.tune_id;

            return settingID !== undefined && settingID !== null
                ? String(settingID)
                : null;
        },

        getResultKey(result, fallback) {
            const settingID = this.getSettingID(result);
            const tuneID =
                result &&
                result.setting &&
                result.setting.tune_id;

            return settingID || tuneID || fallback;
        },

        getAbctransposerUrl(result) {
            const setting = result && result.setting;

            if (!setting || !setting.tunebook) {
                return null;
            }

            const params = new URLSearchParams();
            params.set('tunebook', setting.tunebook);

            if (setting.group) {
                params.set('set', setting.group);

                if (
                    setting.settuneindex !== undefined &&
                    setting.settuneindex !== null
                ) {
                    params.set('settuneindex', setting.settuneindex);
                }
            } else if (
                setting.index !== undefined &&
                setting.index !== null
            ) {
                params.set('tune', setting.index);
            } else {
                return null;
            }

            return `${TRANSPOSER_ORIGIN}/index.php?${params.toString()}`;
        },

        getFolkwikiUrl(result) {
            if (!result || typeof result !== 'object') {
                return null;
            }

            const setting = result.setting || {};
            const directUrl =
                result.url ||
                result.externalUrl ||
                result.external_url ||
                setting.url;

            if (typeof directUrl === 'string' && directUrl.trim()) {
                try {
                    const parsedUrl = new URL(directUrl);

                    if (
                        parsedUrl.protocol === 'https:' ||
                        parsedUrl.protocol === 'http:'
                    ) {
                        return parsedUrl.href;
                    }
                } catch (error) {
                    // Bei ungültiger URL den ID-Fallback versuchen.
                }
            }

            const folkwikiPageID =
                result.settingID !== undefined &&
                result.settingID !== null
                    ? result.settingID
                    : result.setting_id;

            return folkwikiPageID !== undefined &&
                folkwikiPageID !== null &&
                String(folkwikiPageID).trim()
                ? `https://www.folkwiki.se/Musik/${encodeURIComponent(
                    String(folkwikiPageID).trim(),
                )}`
                : null;
        },

        getSpillefolkUrl(result) {
            if (!result || typeof result !== 'object') {
                return null;
            }

            const setting = result.setting || {};
            const directUrl =
                result.url ||
                result.externalUrl ||
                result.external_url ||
                setting.url;

            // Eine vollständige mitgelieferte URL hat Vorrang.
            if (typeof directUrl === 'string' && directUrl.trim()) {
                try {
                    const parsedUrl = new URL(directUrl);

                    if (
                        parsedUrl.protocol === 'https:' ||
                        parsedUrl.protocol === 'http:'
                    ) {
                        return parsedUrl.href;
                    }
                } catch (error) {
                    // Ungültige oder relative URL: ID-Fallback versuchen.
                }
            }

            const settingID =
                result.settingID !== undefined &&
                result.settingID !== null
                    ? result.settingID
                    : result.setting_id !== undefined &&
                      result.setting_id !== null
                        ? result.setting_id
                        : setting.settingID !== undefined &&
                          setting.settingID !== null
                            ? setting.settingID
                            : setting.setting_id !== undefined &&
                              setting.setting_id !== null
                                ? setting.setting_id
                                : setting.tune_id;

            if (
                settingID === undefined ||
                settingID === null ||
                String(settingID).trim() === ''
            ) {
                return null;
            }

            return `${SPILLEFOLK_TUNE_URL}?key=${encodeURIComponent(
                String(settingID),
            )}`;
        },

        getSpillefolkDisplaySetting(result) {
            const setting = {
                ...((result && result.setting) || {}),
            };

            // Ohne Spillefolk-URL nicht auf die lokale
            // Akkerboom-Linkerzeugung für setting.tune_id zurückfallen.
            if (!this.getSpillefolkUrl(result)) {
                delete setting.tune_id;
            }

            return setting;
        },

        getSpillefolkDisplaySettingID(result) {
            // Unbekannte Spillefolk-IDs nicht als lokale IDs interpretieren.
            return this.getSpillefolkUrl(result)
                ? this.getSettingID(result)
                : null;
        },

        getResultsPayload() {
            const results = Array.isArray(this.lastResults)
                ? this.lastResults
                : [];

            return results.map((result) => {
                const setting = result.setting || {};
                const settingID = this.getSettingID(result);

                return {
                    setting,
                    display_name:
                        result.display_name ||
                        result.displayName ||
                        '',
                    aliases: Array.isArray(result.aliases)
                        ? result.aliases
                        : [],
                    score: typeof result.score === 'number'
                        ? result.score
                        : null,
                    settingID,
                    url: settingID
                        ? tuneUrl(String(settingID))
                        : '',
                    source: 'akkerboom',
                };
            });
        },

        handleTransposerMessage(event) {
            const frame = this.$refs.transposerFrame;

            if (event.origin !== TRANSPOSER_ORIGIN) return;
            if (!frame || event.source !== frame.contentWindow) return;

            const message = event.data;
            if (!message || typeof message !== 'object') return;

            if (
                message.type ===
                'abctransposer:ready-for-folkwiki-results'
            ) {
                this.folkwikiResultsReady = true;
                this.sendFolkwikiResultsToIframe();
                return;
            }

            if (message.type === 'folkwiki:ready') {
                this.transposerReady = true;
                this.sendSearchToTransposer();
                return;
            }

            if (!this.transposerRequestId) return;
            if (message.requestId !== this.transposerRequestId) return;

            const expectedResultsType =
                this.lastSearchType === 'name'
                    ? 'abctransposer:name-results'
                    : 'folkwiki:results';

            const expectedErrorType =
                this.lastSearchType === 'name'
                    ? 'abctransposer:name-error'
                    : 'folkwiki:error';

            if (
                message.type === expectedResultsType &&
                Array.isArray(message.results)
            ) {
                this.externalResults = message.results;
                this.externalSearchError = '';
                return;
            }

            if (message.type === expectedErrorType) {
                this.externalSearchError =
                    message.error || 'Abctransposer search failed';
            }
        },

        handleFolkwikiMessage(event) {
            const frame = this.$refs.folkwikiFrame;

            // Mehrere Apps teilen dieselbe Origin. Deshalb auch
            // das konkrete iframe-Fenster prüfen.
            if (event.origin !== FOLKWIKI_ORIGIN) return;
            if (!frame || event.source !== frame.contentWindow) return;

            const message = event.data;
            if (!message || typeof message !== 'object') return;

            if (
                message.type ===
                'folkwiki:ready-for-abctransposer-search'
            ) {
                this.folkwikiReady = true;

                if (this.lastSearchType === 'name') {
                    this.sendNameToFolkwiki();
                } else {
                    this.sendContourToFolkwiki();
                }

                return;
            }

            if (
                message.requestId === this.folkwikiNameRequestId &&
                message.type === 'folkwiki:name-results' &&
                Array.isArray(message.results)
            ) {
                this.folkwikiNameResults = message.results;
                this.folkwikiNameSearchError = '';
                return;
            }

            if (
                message.requestId === this.folkwikiNameRequestId &&
                message.type === 'folkwiki:name-error'
            ) {
                this.folkwikiNameSearchError =
                    message.error || 'Folkwiki name search failed';
                return;
            }

            if (!this.folkwikiRequestId) return;
            if (message.requestId !== this.folkwikiRequestId) return;

            if (
                message.type === 'abctransposer:results' &&
                Array.isArray(message.results)
            ) {
                this.folkwikiResults = message.results;
                this.folkwikiSearchError = '';
                return;
            }

            if (message.type === 'abctransposer:error') {
                this.folkwikiSearchError =
                    message.error || 'Folkwiki contour search failed';
            }
        },

        handleSpillefolkMessage(event) {
            const frame = this.$refs.spillefolkFrame;

            // Nicht nur die gemeinsame GitHub-Pages-Origin prüfen,
            // sondern auch das konkrete Spillefolk-iframe.
            if (event.origin !== SPILLEFOLK_ORIGIN) return;
            if (!frame || event.source !== frame.contentWindow) return;

            const message = event.data;
            if (!message || typeof message !== 'object') return;

            if (
                message.type ===
                'folkwiki:ready-for-abctransposer-search'
            ) {
                this.spillefolkReady = true;
                this.sendContourToSpillefolk();
                return;
            }

            if (!this.spillefolkRequestId) return;
            if (message.requestId !== this.spillefolkRequestId) return;

            if (
                message.type === 'abctransposer:results' &&
                Array.isArray(message.results)
            ) {
                this.spillefolkResults = message.results;
                this.spillefolkSearchError = '';
                return;
            }

            if (message.type === 'abctransposer:error') {
                this.spillefolkSearchError =
                    message.error || 'Spillefolk search failed';
            }
        },

        sendFolkwikiResultsToIframe() {
            const frame = this.$refs.transposerFrame;

            if (!frame || !frame.contentWindow) return;

            frame.contentWindow.postMessage(
                {
                    type: 'folkwiki:additional-results',
                    results: this.getResultsPayload(),
                },
                TRANSPOSER_ORIGIN,
            );
        },

        sendFolkwikiResultsToParent() {
            if (!this.isEmbedded || window.parent === window) return;

            window.parent.postMessage(
                {
                    type: 'folkwiki:additional-results',
                    results: this.getResultsPayload(),
                },
                TRANSPOSER_ORIGIN,
            );
        },

        sendSearchToTransposer() {
            if (!this.transposerReady) return;
            if (this.transposerRequestId) return;

            const isNameSearch = this.lastSearchType === 'name';

            const query = isNameSearch
                ? this.lastNameQuery
                : this.lastContour;

            if (typeof query !== 'string' || !query.trim()) {
                return;
            }

            const frame = this.$refs.transposerFrame;
            if (!frame || !frame.contentWindow) return;

            this.transposerRequestId =
                `${Date.now()}-${Math.random().toString(36).slice(2)}`;

            const message = isNameSearch
                ? {
                    type: 'akkerboom:name-search',
                    requestId: this.transposerRequestId,
                    query: query.trim(),
                }
                : {
                    type: 'folkwiki:search',
                    requestId: this.transposerRequestId,
                    contour: query.trim(),
                };

            frame.contentWindow.postMessage(
                message,
                TRANSPOSER_ORIGIN,
            );
        },

        sendNameToFolkwiki() {
            if (!this.folkwikiReady) return;
            if (this.folkwikiNameRequestId) return;
            if (this.lastSearchType !== 'name') return;

            const query = this.lastNameQuery;

            if (typeof query !== 'string' || !query.trim()) {
                return;
            }

            const frame = this.$refs.folkwikiFrame;
            if (!frame || !frame.contentWindow) return;

            this.folkwikiNameRequestId =
                `${Date.now()}-${Math.random().toString(36).slice(2)}`;

            frame.contentWindow.postMessage(
                {
                    type: 'akkerboom:name-search',
                    requestId: this.folkwikiNameRequestId,
                    query: query.trim(),
                },
                FOLKWIKI_ORIGIN,
            );
        },

        sendContourToFolkwiki() {
            // Folkwiki-Kontursuche nur bei einer Kontursuche starten.
            if (this.lastSearchType !== 'contour') return;
            if (!this.folkwikiReady) return;
            if (this.folkwikiRequestId) return;

            if (
                typeof this.lastContour !== 'string' ||
                !this.lastContour.trim()
            ) {
                return;
            }

            const frame = this.$refs.folkwikiFrame;
            if (!frame || !frame.contentWindow) return;

            this.folkwikiRequestId =
                `${Date.now()}-${Math.random().toString(36).slice(2)}`;

            frame.contentWindow.postMessage(
                {
                    type: 'abctransposer:search',
                    requestId: this.folkwikiRequestId,
                    contour: this.lastContour.trim(),
                },
                FOLKWIKI_ORIGIN,
            );
        },

        sendContourToSpillefolk() {
            // Spillefolk-Kontursuche nur bei einer Kontursuche starten.
            if (this.lastSearchType !== 'contour') return;
            if (!this.spillefolkReady) return;
            if (this.spillefolkRequestId) return;

            if (
                typeof this.lastContour !== 'string' ||
                !this.lastContour.trim()
            ) {
                return;
            }

            const frame = this.$refs.spillefolkFrame;
            if (!frame || !frame.contentWindow) return;

            this.spillefolkRequestId =
                `${Date.now()}-${Math.random().toString(36).slice(2)}`;

            frame.contentWindow.postMessage(
                {
                    type: 'abctransposer:search',
                    requestId: this.spillefolkRequestId,
                    contour: this.lastContour.trim(),
                },
                SPILLEFOLK_ORIGIN,
            );
        },
    },
};
</script>

<style scoped>
.resultsTableWrapper {
    display: block;
    max-width: min(90vh, 90vw);
}

.resultsTable > a:nth-child(odd) {
    background: #efefef;
}

.contour-debug {
    margin: 1rem 0;
    padding: 0.75rem;
    background: #f4f4f4;
    overflow-wrap: anywhere;
}

.contour-debug pre {
    white-space: pre-wrap;
    margin-bottom: 0;
}

.external-results {
    margin-top: 2rem;
}

.external-source-name {
    color: #d4135b;
}

.external-error {
    color: #b00020;
}

.hidden-search-frame {
    position: absolute;
    width: 1px;
    height: 1px;
    left: -10000px;
    border: 0;
}
</style>
