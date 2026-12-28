// Modified by David Fernández, 2026. See git history for details.

import * as Comlink from '@/js/comlink.js';
import store from '@/services/store.js';
import router from '@/router/index.js';
import eventBus from '@/eventBus';
import ffConfig from '@/ffConfig.js';
import {
    HistoryItem
} from '@/js/schema';

class FFBackend {
    /* Yet another layer of abstraction. This class is the route that all
            information to / from the WebAssembly backend must pass through.
            This is the class that the app directly uses to make use of folkfriend.
            It uses comlink and callbacks to communicate with the worker thread,
            which actually loads in the WebAssembly module.
        */

    constructor() {
        const worker = new Worker(new URL('@/services/worker.js', import.meta.url));
        this.folkfriendWorker = Comlink.wrap(worker);

        this.folkfriendWorker.onIndexLoad(Comlink.proxy(() => {
            eventBus.$emit('indexLoaded');
        }));
    }

    async version() {
        return new Promise(resolve => {
            this.folkfriendWorker.version(Comlink.proxy(version => {
                resolve(version);
            }));
        });
    }

    async setupTuneIndex() {
        const analyticsData = await new Promise(resolve => {
            this.folkfriendWorker.setupTuneIndex(Comlink.proxy(analyticsData => {
                resolve(analyticsData);
            }));
        });
        store.state.tuneIndexVersion = analyticsData.tune_index_metadata_version;
        store.logAnalyticsEvent('tune_index_init', analyticsData).then();
    }

    async setSampleRate(sampleRate) {
        // Same check as in folkfriend::feature::signal::validate_sample_rate
        let isValid = sampleRate < ffConfig.SAMPLE_RATE_MAX && sampleRate > ffConfig.SAMPLE_RATE_MIN;
        if (!isValid) {
            throw {
                name: 'SampleRateError',
                message: `Invalid sample rate: ${sampleRate} Hz`
            };
        }

        await this.folkfriendWorker.setSampleRate(sampleRate);
    }

    async feedEntirePCMSignal(PCMSignal) {
        await this.folkfriendWorker.feedEntirePCMSignal(PCMSignal);
    }

    async feedSinglePCMWindow(PCMWindow) {
        await this.folkfriendWorker.feedSinglePCMWindow(PCMWindow);
    }

    async flushPCMBuffer() {
        await this.folkfriendWorker.flushPCMBuffer();
    }

    async transcribePCMBuffer() {
        console.time('transcribe-pcm-buffer');
        return new Promise(resolve => {
            this.folkfriendWorker.transcribePCMBuffer(Comlink.proxy(contour => {
                console.timeEnd('transcribe-pcm-buffer');
                resolve(contour);
            }));
        });
    }

    async runTranscriptionQuery(query) {
        console.time('run-transcription-query');
        return new Promise(resolve => {
            this.folkfriendWorker.runTranscriptionQuery(query, Comlink.proxy(response => {
                console.timeEnd('run-transcription-query');
                resolve(response.slice(0, 5));
            }));
        });
    }

    async hasConfidentMatch() {
        // Transcribe and search what has been recorded so far, without
        //  stopping the recording.
        const cents = await new Promise(resolve => {
            this.folkfriendWorker.tuningOffsetCents(Comlink.proxy(resolve));
        });
        console.debug(`tuning ${cents >= 0 ? '+' : ''}${Math.round(cents)} cents from A = 440 Hz`);

        const contour = await new Promise(resolve => {
            this.folkfriendWorker.transcribePCMBufferSnapshot(Comlink.proxy(resolve));
        });

        try {
            if (JSON.parse(contour)['error']) {
                return false;
            }
        } catch (e) {
            // Not JSON, so a contour rather than an error
        }

        const results = await new Promise(resolve => {
            this.folkfriendWorker.runTranscriptionQuery(contour, Comlink.proxy(resolve));
        });
        if (!Array.isArray(results) || results.length === 0) {
            return false;
        }

        const best = results[0].score;
        const runnerUp = results.length > 1 ? results[1].score : 0;
        const confident = best >= ffConfig.EARLY_STOP_MIN_SCORE &&
            best - runnerUp >= ffConfig.EARLY_STOP_MIN_MARGIN;
        console.debug('early stop check', confident, results.slice(0, 3).map(
            r => `${r.display_name} ${r.score.toFixed(3)} (${r.transposition >= 0 ? '+' : ''}${r.transposition} st)`
        ));
        return confident;
    }

    async submitFilledBuffer() {
        let t0 = performance.now();
        const contour = await this.transcribePCMBuffer();

        store.state.lastSearchType = 'contour';
        store.state.lastNameQuery = '';
        store.state.lastContour = contour;

        let tEnd = performance.now();

        console.debug('contour', contour);

        store.logAnalyticsEvent('transcription', {
            'wall_time': tEnd - t0,
            'contour': contour,
            'contour_length': contour.length,
        }).then();

        try {
            let errorMsg = JSON.parse(contour)['error'];
            if (errorMsg) {
                eventBus.$emit('searchError', errorMsg);
                store.setSearchState(store.searchStates.READY);
                return;
            }
        } catch (e) {
            if (!(e instanceof SyntaxError)) {
                store.setSearchState(store.searchStates.READY);
                throw e;
            }
        }

        // If we have limited the recording time, then the query will probably
        //  be short, and so it's sensible to run a search query. Users can
        //  disable the automatic querying if they desire, for example if
        //  transcribing a new and/or long tune to sheet music.
        const doQuery = !store.userSettings.advancedMode;

        if (doQuery) {
            let t0 = performance.now();
            const queryResults = await this.runTranscriptionQuery(contour);
            let tEnd = performance.now();

            const highestScore = (queryResults[0] || {
                score: 0
            }).score;

            store.logAnalyticsEvent('transcription_query', {
                'wall_time': tEnd - t0,
                'query_length': contour.length,
                'highest_score': highestScore,
            }).then();

            // No point proceeding if not a single sensible note was found...
            if (highestScore === 0) {
                eventBus.$emit('searchError', 'Could not detect any music');
                store.setSearchState(store.searchStates.READY);
                return;
            }

            console.debug('results', queryResults.map(
                r => `${r.display_name} ${r.score.toFixed(3)} (${r.transposition >= 0 ? '+' : ''}${r.transposition} st)`
            ));
            store.state.lastResults = queryResults;

            router.push({
                name: 'results'
            });
            eventBus.$emit('childViewActivated');
        }

        store.addToHistory(new HistoryItem({
            contour: contour
        }));

        if (!doQuery) {
            router.push({
                name: 'results'
            });
            eventBus.$emit('childViewActivated');
        }

        store.setSearchState(store.searchStates.READY);
    }

    async runNameQuery(query) {
        return new Promise(resolve => {
            this.folkfriendWorker.runNameQuery(query, Comlink.proxy(response => {
                resolve(response);
            }));
        });
    }
}

const ffBackend = new FFBackend();
export default ffBackend;
