<template>
    <div>
        <v-container
            v-if="lastResults.length"
            class="viewContainerWrapper"
        >
            <h1 class="my-2">
                Results
            </h1>

            <v-list class="resultsTable">
                <ResultRow
                    v-for="(result, index) in displayedResults"
                    :key="getResultKey(result, `local-${index}`)"
                    :setting="result.setting || {}"
                    :display-name="result.display_name || result.displayName || ''"
                    :aliases="Array.isArray(result.aliases) ? result.aliases : []"
                    :setting-i-d="getSettingID(result)"
                    :score="result.score"
                    source="spillefolk"
                />
            </v-list>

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
                v-if="folkwikiResults.length || folkwikiSearchError"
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

                <v-list
                    v-if="folkwikiResults.length"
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
        </v-container>

        <v-container v-else>
            <h1 class="my-2">
                Results
            </h1>

            <div
                v-if="lastContour !== null"
                class="contour-debug"
            >
                <strong>Contour (Debug):</strong>
                <pre>{{ lastContour }}</pre>
            </div>

            <p>
                Record audio to search the melody database.
            </p>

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
                v-if="folkwikiResults.length || folkwikiSearchError"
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

                <v-list
                    v-if="folkwikiResults.length"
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
        </v-container>

        <iframe
            v-if="!isEmbedded"
            ref="transposerFrame"
            title="Abctransposer contour search"
            src="https://www.abctransposer.de/mic.html"
            class="hidden-search-frame"
            tabindex="-1"
            aria-hidden="true"
        />

        <iframe
            v-if="!isEmbedded"
            ref="folkwikiFrame"
            title="Folkwiki contour search"
            src="https://jensisjensis.github.io/folkwiki-rec/"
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

            // Do not create nested search if this view is itself
            // embedded in another application.
            isEmbedded: window.parent !== window,

            // Abctransposer search state.
            externalResults: [],
            externalSearchError: '',
            transposerReady: false,
            transposerRequestId: null,
            folkwikiResultsReady: false,

            // Folkwiki search state.
            folkwikiResults: [],
            folkwikiSearchError: '',
            folkwikiReady: false,
            folkwikiRequestId: null,
        };
    },

    computed: {
        displayedResults() {
            return this.lastResults.slice(0, 3);
        },

        displayedExternalResults() {
            return this.externalResults.slice(0, 3);
        },

        displayedFolkwikiResults() {
            return this.folkwikiResults.slice(0, 3);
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
                    // Ignore an invalid direct URL and try the ID fallback.
                }
            }

            // This fallback assumes setting_id/settingID is a Folkwiki page ID.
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
                    source: 'spillefolk',
                };
            });
        },

        handleTransposerMessage(event) {
            const frame = this.$refs.transposerFrame;

            // Accept messages only from the expected Abctransposer iframe.
            if (event.origin !== TRANSPOSER_ORIGIN) return;
            if (!frame || event.source !== frame.contentWindow) return;

            const message = event.data;
            if (!message || typeof message !== 'object') return;

            // Abctransposer's Results view is ready to receive Folkwiki results.
            if (
                message.type ===
                'abctransposer:ready-for-folkwiki-results'
            ) {
                this.folkwikiResultsReady = true;
                this.sendFolkwikiResultsToIframe();
                return;
            }

            // Existing Folkwiki-to-Abctransposer contour-search handshake.
            if (message.type === 'folkwiki:ready') {
                this.transposerReady = true;
                this.sendContourToTransposer();
                return;
            }

            if (message.requestId !== this.transposerRequestId) return;

            if (
                message.type === 'folkwiki:results' &&
                Array.isArray(message.results)
            ) {
                this.externalResults = message.results;
                this.externalSearchError = '';
                return;
            }

            if (message.type === 'folkwiki:error') {
                this.externalSearchError =
                    message.error || 'Abctransposer search failed';
            }
        },

        handleFolkwikiMessage(event) {
            const frame = this.$refs.folkwikiFrame;

            // Origin alone is insufficient when multiple apps share the
            // GitHub Pages origin; verify the exact iframe window as well.
            if (event.origin !== FOLKWIKI_ORIGIN) return;
            if (!frame || event.source !== frame.contentWindow) return;

            const message = event.data;
            if (!message || typeof message !== 'object') return;

            if (
                message.type ===
                'folkwiki:ready-for-abctransposer-search'
            ) {
                this.folkwikiReady = true;
                this.sendContourToFolkwiki();
                return;
            }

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
                    message.error || 'Folkwiki search failed';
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

        sendContourToTransposer() {
            if (!this.transposerReady) return;
            if (this.transposerRequestId) return;
            if (
                typeof this.lastContour !== 'string' ||
                !this.lastContour.trim()
            ) {
                return;
            }

            const frame = this.$refs.transposerFrame;
            if (!frame || !frame.contentWindow) return;

            this.transposerRequestId =
                `${Date.now()}-${Math.random().toString(36).slice(2)}`;

            frame.contentWindow.postMessage(
                {
                    type: 'folkwiki:search',
                    requestId: this.transposerRequestId,
                    contour: this.lastContour.trim(),
                },
                TRANSPOSER_ORIGIN,
            );
        },

        sendContourToFolkwiki() {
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
