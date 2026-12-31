<!-- GENERATED FILE -- DO NOT EDIT.
     Regenerate with: python tools/gen_filemap.py
     Source of truth is the code itself; this file is derived from it. -->

# File Map

Mechanical inventory of the Python surface, derived from the AST. Use it to check
whether a module, class, or function exists and where it lives. Line numbers are
accurate only as of the last regeneration -- if something looks wrong, regenerate
rather than trusting this file:

```bash
python tools/gen_filemap.py
```

**110 Python files.**

## `src/`

### `src/advisors.py` — 527 lines

Advisor backends: retrieval, generation, and the routing between them.

- `class Retrieval` (L100)
- `class Advice` (L122)
- `class AdvisorBackend` (L131)
  - `analyze_dialogue()`
- `chat_endpoint()` (L151)
- `class LlmAdvisor` (L168)
  - `_post()`
  - `complete()`
- `rehearse()` (L236)
- `build_messages()` (L266)
- `is_pass()` (L279)
- `class _Liveness` (L288)
- `class AdvisorPipeline` (L305)
  - `submit()`
  - `_retrieve()`
  - `_llm_loop()`
  - `_run_one()`
  - `_emit()`
  - `shutdown()`
  - `status()`
- `build_advisor()` (L493)

### `src/app.py` — 1632 lines

- `mute_event_loop_closed()` (L14)
- `read_host_header()` (L47)
- `prepare_environment()` (L91)
- `begin_capture()` (L100)
- `clear_failure()` (L148)
- `end_capture()` (L165)
- `engine()` (L176)
- `get_global_access_code()` (L184)
- `choose_folder()` (L332)
- `points_off_machine()` (L351)
- `render_model_availability()` (L361)
- `render_configure()` (L405)
- `render_archive()` (L583)
- `render_readiness()` (L793)
- `_input_device_names()` (L835)
- `_default_input_name()` (L851)
- `_render_microphone_picker()` (L860)
- `_advisor_html()` (L975)
- `_advisor_status_html()` (L1011)
- `_transcript_html()` (L1048)
- `_translation_html()` (L1102)
- `render_last_session()` (L1118)
- `_reset_translation_controls()` (L1156)
- `_render_translation_controls()` (L1162)
- `render_preflight()` (L1232)
- `_running_live_panes()` (L1527)

### `src/asr_eval.py` — 143 lines

Pure helpers for ASR bake-off fixtures and scoring.

- `assert_fixture_path_allowed()` (L19)
- `write_wav_mono_int16()` (L28)
- `load_wav_mono_float32()` (L41)
- `iter_fixture_wavs()` (L86)
- `score_nonspeech_texts()` (L99)
- `looks_traditional_chinese()` (L131)

### `src/audio_archive.py` — 222 lines

Durable per-track WAV capture. stdlib `wave`, a queue, and a writer thread.

- `track_path()` (L58)
- `class TrackWriter` (L63)
  - `open()`
  - `write()`
  - `close()`
  - `_writer_loop()`
  - `duration_s()`
  - `capture_report()`
  - `summary()`

### `src/audio_devices.py` — 83 lines

Input-device enumeration. Nothing here loads a model or opens a stream.

- `list_input_devices()` (L25)
- `default_input_name()` (L43)
- `resolve_input_device()` (L55)

### `src/bootstrap.py` — 871 lines

Configuration, path derivation and startup readiness.

- `class Field` (L45)
- `read_settings()` (L178)
- `_quote()` (L198)
- `render_env()` (L208)
- `write_settings()` (L234)
- `delete_settings()` (L269)
- `normalize_root()` (L285)
- `derive_paths()` (L299)
- `resolve_archive_dir()` (L313)
- `is_configured()` (L321)
- `missing_required()` (L326)
- `format_bytes()` (L333)
- `_tree_stats()` (L342)
- `inspect_root()` (L370)
- `_is_writable()` (L386)
- `provisional_enabled()` (L408)
- `early_preview_enabled()` (L413)
- `preview_agreement_enabled()` (L419)
- `fingerprint()` (L425)
- `enforce_offline()` (L444)
- `apply_environment()` (L478)
- `applied_fingerprint()` (L503)
- `needs_restart()` (L508)
- `begin_boot()` (L541)
- `invalidate_boot()` (L549)
- `current_boot_id()` (L561)
- `get_readiness()` (L566)
- `set_readiness()` (L571)
- `is_ready()` (L581)
- `progress_snapshot()` (L585)
- `_record_progress()` (L591)
- `resolved_model()` (L603)
- `required_repos()` (L608)
- `essential_repos()` (L618)
- `weights_present()` (L645)
- `repo_cache_dir()` (L665)
- `expected_repo_bytes()` (L678)
- `_watch_repo_bytes()` (L705)
- `_fetch_missing()` (L730)
- `download_models()` (L752)
- `index_status()` (L824)
- `_host_only()` (L847)
- `is_local_host()` (L858)

### `src/build_index.py` — 115 lines

- `build_knowledge_index()` (L23)

### `src/capture_isolation.py` — 83 lines

Opt-in playback controller. No audio stack or Streamlit imports at boot.

- `options()` (L10)
- `live_poll()` (L27)
- `class IsolationRun` (L31)
  - `on_event()`
  - `start()`
  - `play()`
  - `report()`

### `src/capture_worker.py` — 170 lines

One independent PortAudio interpreter per live track, with no model or UI imports.

- `serve()` (L20)
- `class LiveInput` (L66)
  - `start()`
  - `_receive()`
  - `close()`

### `src/dialogue_buffer.py` — 300 lines

- `_empty_slot()` (L24)
- `class DialogueBuffer` (L28)
  - `start_session()`
  - `finish_session()`
  - `_append()`
  - `add_entry()`
  - `set_translation()`
  - `set_advice()`
  - `get_advice_slots()`
  - `set_provisional()`
  - `live_captions()`
  - `get_full_dialogue()`
  - `get_formatted_dialogue()`
  - `get_last_role()`
  - `clear()`

### `src/diarize.py` — 420 lines

Voice separation: which lines share a speaker, and a proposal for who they are.

- `label_for()` (L90)
- `available()` (L95)
- `install()` (L104)
- `is_cloud_pipeline()` (L125)
- `_pinned_python()` (L160)
- `_run_pinned()` (L168)
- `run()` (L206)
- `_annotation_from()` (L283)
- `_auth_hint()` (L304)
- `speaker_at()` (L313)
- `candidate_names()` (L350)
- `propose_titles()` (L366)
- `render_table()` (L395)

### `src/global_state.py` — 685 lines

- `class GlobalState` (L41)
  - `_init_once()`
  - `warm_up()`
  - `set_microphone()`
  - `start_recording()`
  - `_start_translation()`
  - `_release_translation_after_failed_start()`
  - `_attach_translation_listeners()`
  - `_start_system_audio()`
  - `_stop_system_audio()`
  - `stop_recording()`
  - `release_engine()`
  - `_close_session_record()`
  - `_atexit_stop()`
  - `_publish_advice()`
  - `_local_rag_worker_loop()`
- `get_global_state()` (L684)

### `src/knowledge_store.py` — 207 lines

The knowledge index, in Qdrant. One API for the local collection and a remote one (V29).

- `describe_target()` (L54)
- `open_client()` (L60)
- `write_index()` (L88)
- `read_manifest()` (L133)
- `cosine_pinned()` (L163)
- `status()` (L168)
- `_close()` (L202)

### `src/local_advisor.py` — 208 lines

- `is_worth_embedding()` (L30)
- `class LocalAdvisor` (L42)
  - `open()`
  - `close()`
  - `analyze_dialogue()`

### `src/local_artifacts.py` — 114 lines

Explicit app installs only. A benchmark cache cannot confer admission or opt-in.

- `inventory()` (L13)
- `class Artifact` (L36)
  - `path()`
  - `receipt()`
  - `installed()`
  - `verify()`
  - `load()`

### `src/local_subtitles.py` — 108 lines

Optional offline subtitle engines. No model or package imports during preflight.

- `class Apple` (L9)
  - `read()`
  - `translate()`
  - `close()`
- `prompt()` (L77)
- `class GGUF` (L87)
  - `translate()`
  - `close()`

### `src/model_search.py` — 337 lines

Whether a configured model still exists, and a prompt for finding a replacement.

- `class LocalASR` (L75)
  - `complete()`
- `_reviewed_speech()` (L91)
- `disqualified_reason()` (L111)
- `disclosure()` (L127)
- `family_for()` (L140)
- `availability()` (L163)
- `build_search_prompt()` (L206)
- `replacement_advice()` (L246)
- `speech_option()` (L262)
- `speech_label()` (L274)
- `speech_installation()` (L285)
- `unsupported_configuration()` (L319)
- `unsupported_chip()` (L323)

### `src/postmeeting.py` — 336 lines

The post-meeting prompt appended to every session transcript.

- `build_prompt()` (L53)
- `render_block()` (L240)
- `extract()` (L261)
- `audio_paths()` (L274)
- `list_sessions()` (L291)
- `read_prompt()` (L330)

### `src/relisten.py` — 548 lines

Re-transcribe a retained meeting from its audio, and fill in what the live path dropped.

- `default_model()` (L71)
- `relistened_path()` (L83)
- `read_wav_mono_int16()` (L89)
- `segment()` (L108)
- `_join()` (L154)
- `vocabulary_from()` (L159)
- `track_starts()` (L192)
- `normalize_vocabulary()` (L222)
- `vocabulary_backtick()` (L241)
- `run()` (L255)
- `_render()` (L419)

### `src/repetition.py` — 158 lines

Fold recogniser loops in a re-listened line, without deleting the turn.

- `_is_cjk()` (L41)
- `_latin_unit()` (L45)
- `_tokens()` (L63)
- `_best_run()` (L67)
- `_collapse_latin_loops()` (L110)
- `_collapse_ngrams()` (L133)
- `collapse_repetition()` (L151)

### `src/system_audio.py` — 226 lines

Lifecycle of the system-audio capture helper, and which backend a machine can use.

- `_macos_version()` (L42)
- `tap_capability()` (L50)
- `blackhole_device()` (L71)
- `available_backend()` (L85)
- `reinitialize_portaudio()` (L101)
- `wait_for_device()` (L116)
- `class SystemAudioTap` (L149)
  - `start()`
  - `stop()`

### `src/text_filters.py` — 109 lines

Pure text filters applied to ASR output before it reaches the dialogue buffer.

- `normalize_phrase()` (L63)
- `is_acceptable()` (L72)

### `src/transcriber.py` — 913 lines

- `agreed_prefix()` (L43)
- `class Preview` (L53)
- `class ASRBackend` (L58)
- `_local_model()` (L65)
- `normalize_language()` (L78)
- `resolve_backend()` (L100)
- `release_models()` (L157)
- `class PlaybackWindow` (L214)
  - `begin()`
  - `end()`
  - `contains()`
- `class CaptureClock` (L231)
  - `observe()`
  - `totals()`
  - `warning()`
- `class Transcriber` (L296)
  - `find_device_index()`
  - `warm_model()`
  - `_capture_loss()`
  - `_receive_live()`
  - `_audio_callback()`
  - `get_rms()`
  - `_passes_gate()`
  - `_offer_preview()`
  - `_decode_preview()`
  - `_clear_preview()`
  - `_processing_thread()`
  - `_inference_thread()`
  - `feed_wav()`
  - `set_device()`
  - `capture_report()`
  - `start()`
  - `stop()`

### `src/translation.py` — 1059 lines

Optional bilingual subtitles, phase 1: a derived, display-only second line under a turn.

- `_is_han()` (L112)
- `_is_latin()` (L117)
- `script_class()` (L121)
- `decide()` (L138)
- `class TranslationSettings` (L168)
  - `armed_for()`
  - `from_arming()`
- `normalize_glossary()` (L208)
- `parse_glossary()` (L229)
- `arming_from_inputs()` (L251)
- `build_instruction()` (L264)
- `class TranslatorBackend` (L287)
  - `translate()`
  - `close()`
- `class LocalTranslator` (L306)
  - `label()`
- `_reviewed_translator()` (L324)
- `pair_refusal()` (L352)
- `local_backend_status()` (L371)
- `build_local_backend()` (L378)
- `companion_path()` (L407)
- `class BilingualCompanion` (L413)
  - `create()`
  - `register()`
  - `complete()`
  - `close()`
  - `_take()`
  - `_run()`
  - `_render()`
- `class _Item` (L603)
- `class _Run` (L618)
  - `put()`
- `class TranslationWorker` (L639)
  - `submit()`
  - `pending()`
  - `_write()`
  - `_emit()`
  - `_terminal()`
  - `_finish()`
  - `_run()`
  - `run_pending()`
  - `handle()`
  - `_start_pump_job()`
  - `_pump_loop()`
  - `_close_backend_once()`
  - `stop()`
- `class TranslationService` (L957)
  - `companion_error()`
  - `_time_label()`
  - `_terminal()`
  - `on_turn()`
  - `shutdown()`

### `src/voice_gate.py` — 164 lines

Decide whether a segment contains speech, before it costs a decode.

- `available()` (L53)
- `_load()` (L62)
- `has_speech()` (L92)
- `settings_from()` (L116)
- `is_live()` (L141)

## `tests/`

### `tests/conftest.py` — 23 lines

Keep the suite out of the operator's private directories.

*No top-level classes or functions.*

## `tests/unit/`

### `tests/unit/test_advisor.py` — 270 lines

The retrieval backend: what it scores, what it serves, and what it says when it cannot.

- `class _StubEmbedder` (L37)
  - `encode()`
- `local_index()` (L50)
- `_build()` (L60)
- `test_the_advisor_loads_the_model_the_collection_names()` (L67)
- `test_a_match_above_the_threshold_is_served()` (L80)
- `test_a_below_threshold_query_still_returns_its_score()` (L92)
- `test_a_repeated_match_is_suppressed_for_display_but_still_scored()` (L108)
- `test_a_missing_index_reports_why_rather_than_returning_nothing()` (L122)
- `test_a_collection_with_the_wrong_distance_metric_refuses_to_serve()` (L135)
- `test_an_empty_collection_says_it_is_empty_rather_than_missing()` (L161)
- `test_filler_shorter_than_ten_characters_is_not_scored()` (L180)
- `test_closing_releases_the_lock_and_reopening_keeps_the_loaded_model()` (L194)
- `test_the_serve_threshold_is_the_one_the_router_uses()` (L214)
- `test_a_short_chinese_question_is_not_filler()` (L222)
- `test_genuine_filler_is_still_dropped_in_both_scripts()` (L236)
- `test_latin_behaviour_is_unchanged()` (L241)
- `test_the_weighting_is_declared_a_heuristic_not_a_measurement()` (L247)
- `test_the_cue_cap_is_three_and_is_the_number_the_operator_chose()` (L257)
- `test_retrieval_defaults_keep_every_existing_reader_working()` (L264)

### `tests/unit/test_advisor_backends.py` — 606 lines

Fanning an utterance out to the two advisor slots, and the transport to the generative one.

- `class _StubRetriever` (L34)
  - `analyze_dialogue()`
- `class _StubLlm` (L44)
  - `complete()`
- `_collector()` (L65)
- `_wait_for()` (L76)
- `test_both_slots_receive_the_same_utterance()` (L92)
- `test_a_high_scoring_match_does_not_suppress_the_generative_slot()` (L108)
- `test_a_low_scoring_utterance_still_reaches_the_generative_slot()` (L123)
- `test_a_broken_index_does_not_change_what_the_generative_slot_receives()` (L138)
- `test_the_retrieved_cue_is_gated_by_its_own_threshold_and_only_its_own()` (L157)
- `test_no_grounding_is_attached_to_the_request()` (L170)
- `test_llm_only_sends_unconditionally_because_the_prompt_is_the_threshold()` (L188)
- `test_submit_returns_before_the_remote_call_finishes()` (L206)
- `test_a_newer_utterance_replaces_a_queued_one()` (L219)
- `test_a_declined_generation_is_reported_as_declined_not_as_silence()` (L246)
- `test_an_unreachable_host_is_an_error_state_with_the_reason()` (L260)
- `test_a_retrieval_backend_that_raises_does_not_take_the_session_down()` (L273)
- `test_the_score_reaches_the_status_even_when_nothing_matched()` (L285)
- `test_the_system_prompt_permits_returning_nothing()` (L298)
- `test_declining_is_recognised_through_the_punctuation_models_add()` (L309)
- `test_a_real_answer_is_not_mistaken_for_a_decline()` (L313)
- `test_both_shapes_of_base_url_reach_the_same_endpoint()` (L325)
- `test_the_credential_is_sent_as_a_bearer_token_and_the_reply_is_unwrapped()` (L331)
- `test_an_unreachable_endpoint_returns_an_error_rather_than_raising()` (L353)
- `test_an_unrecognised_response_shape_is_reported_not_swallowed()` (L363)
- `stub_llm_server()` (L383)
- `test_a_real_round_trip_over_a_socket()` (L422)
- `test_a_host_that_does_not_answer_in_time_is_an_error_not_a_hang()` (L437)
- `test_neither_slot_armed_builds_nothing_at_all()` (L454)
- `test_arming_the_llm_without_a_base_url_leaves_the_slot_empty()` (L459)
- `test_the_factory_reuses_a_retriever_rather_than_reloading_the_model()` (L463)
- `test_the_llm_slot_is_built_from_a_host_and_a_credential_only()` (L473)
- `test_the_rehearsal_uses_the_production_prompt()` (L493)
- `test_a_decline_is_reported_as_a_decline_and_not_as_a_failure()` (L506)
- `test_an_answer_comes_back_verbatim_and_unjudged()` (L517)
- `test_a_dead_endpoint_is_reported_per_question_rather_than_aborting()` (L527)
- `test_blank_lines_are_not_sent()` (L537)
- `test_no_questions_is_no_calls()` (L546)
- `test_the_default_questions_include_something_that_should_be_declined()` (L552)
- `test_a_single_cue_reaches_the_slot_verbatim()` (L561)
- `test_three_cues_arrive_as_ONE_advice_numbered_and_strongest_first()` (L575)
- `test_a_cue_below_the_gate_is_never_padded_in()` (L596)

### `tests/unit/test_analyze_soak_contention.py` — 116 lines

Unit tests for tools/analyze_soak_contention.py (no audio, no devices, no NPU).

- `segment_line()` (L24)
- `accepted_line()` (L29)
- `write()` (L33)
- `parse()` (L39)
- `test_text_attaches_to_the_segment_it_followed()` (L46)
- `test_a_dropped_segment_keeps_none_and_does_not_steal_the_next_text()` (L53)
- `test_text_does_not_cross_roles()` (L64)
- `test_a_matching_ms_is_required_so_a_later_line_cannot_be_claimed()` (L71)
- `test_shifting_preserves_every_window_length()` (L80)
- `test_shifting_can_change_the_labels()` (L89)
- `test_a_shift_of_exactly_the_span_is_a_no_op()` (L101)
- `test_median_ratio_withholds_itself_when_a_group_is_too_small()` (L113)

### `tests/unit/test_app_screens.py` — 884 lines

Screen-routing tests for `src/app.py`, driven through Streamlit's own app-test harness.

- `app_env()` (L40)
- `configure()` (L74)
- `assert_nothing_heavy_was_imported()` (L82)
- `test_an_undeterminable_origin_is_treated_as_remote_and_says_so()` (L90)
- `test_an_unconfigured_local_machine_gets_a_blank_form_not_an_error()` (L104)
- `test_credentials_render_masked_and_their_dependants_are_disabled()` (L123)
- `test_saving_is_blocked_until_the_one_required_field_is_filled()` (L143)
- `test_the_folder_dialog_fills_the_field_it_belongs_to()` (L159)
- `test_reset_through_the_ui_deletes_the_env_file_and_nothing_else()` (L182)
- `test_a_configured_machine_reaches_preflight_with_nothing_loaded()` (L207)
- `test_local_speaker_mode_has_no_start_capture()` (L239)
- `test_the_retrieval_toggle_cannot_be_armed_without_an_index()` (L259)
- `_grant_local_origin_only()` (L276)
- `test_the_generative_row_is_hidden_entirely_until_a_host_is_configured()` (L288)
- `test_arming_the_generative_advisor_warns_that_its_output_is_unverified()` (L304)
- `test_a_local_llm_host_is_not_warned_about_as_if_it_left_the_machine()` (L329)
- `test_an_off_machine_llm_host_says_the_transcript_leaves()` (L344)
- `test_archive_mode_loads_nothing()` (L357)
- `test_archive_mode_still_exports_the_storage_root()` (L377)
- `test_an_empty_archive_is_a_state_not_a_blank_page()` (L397)
- `_archive_with()` (L414)
- `test_relisten_is_disabled_when_no_audio_was_retained()` (L425)
- `test_relisten_is_offered_when_the_audio_is_there()` (L442)
- `test_relisten_survives_an_unmet_precondition_of_speaker_separation()` (L460)
- `test_speaker_separation_is_off_until_asked_for_even_when_installed()` (L487)
- `test_speaker_separation_states_its_cost_before_it_is_installed()` (L506)
- `test_speaker_separation_asks_for_the_token_only_once_it_is_installed()` (L529)
- `test_the_labels_are_declared_anonymous_before_anything_runs()` (L552)
- `test_a_remote_device_before_start_gets_a_waiting_state()` (L573)
- `test_moving_the_storage_root_in_a_live_process_demands_a_restart()` (L591)
- `_fake_devices()` (L613)
- `test_the_microphone_dropdown_defaults_to_following_the_system()` (L627)
- `test_a_stored_microphone_that_is_gone_is_shown_rather_than_dropped()` (L651)
- `test_the_participant_track_is_not_selectable()` (L672)
- `test_a_device_appearing_does_not_reset_the_operators_choice()` (L688)
- `test_a_selected_device_that_goes_away_is_kept_and_flagged()` (L718)
- `test_the_archive_is_closed_while_the_engine_is_busy()` (L738)
- `test_the_archive_opens_once_the_engine_has_been_released()` (L758)
- `test_a_failed_start_can_be_retried_in_place()` (L772)
- `test_retrying_returns_to_idle_so_the_promise_of_idle_stays_true()` (L793)
- `test_reviewed_speech_requires_opt_in_and_reset_restores_default()` (L810)
- `test_running_captions_and_track_failures()` (L829)

### `tests/unit/test_asr_eval.py` — 78 lines

Unit tests for ASR bake-off helpers (tmp_path only — no real fixtures/asr audio).

- `test_write_load_roundtrip()` (L16)
- `test_resample_halves_length()` (L29)
- `test_refuse_private_trees()` (L39)
- `test_iter_fixture_wavs()` (L47)
- `test_score_nonspeech_texts_separates_model_from_filter()` (L59)
- `test_looks_traditional_chinese()` (L75)

### `tests/unit/test_asr_registry.py` — 245 lines

Local ASR admission, restart, loader and disclosure contracts.

- `stack()` (L20)
- `test_no_implicit_opt_in_or_unknown_artifact()` (L32)
- `test_configuration_selects_local_backend_after_restart()` (L47)
- `test_default_still_uses_whisper()` (L78)
- `test_local_model_never_enters_download_queue()` (L89)
- `test_archive_before_cold_start()` (L103)
- `test_local_language_adapter()` (L150)
- `test_speech_menu_installation()` (L161)
- `test_optional_models_only_require_m4()` (L174)
- `test_chip_requirement()` (L187)
- `test_reviewed_speech_only_loads_from_verified_opt_in()` (L199)
- `test_compact_speech_options_keep_capacity_and_provenance()` (L233)

### `tests/unit/test_audio_archive.py` — 383 lines

Durable capture: what lands on disk, and what happens when it cannot.

- `_block()` (L26)
- `_read()` (L30)
- `_drain()` (L41)
- `test_what_goes_in_is_what_comes_out()` (L47)
- `test_the_header_carries_the_final_length_after_close()` (L67)
- `test_the_callback_is_never_blocked_by_the_disk()` (L84)
- `test_a_full_queue_drops_and_counts_rather_than_blocking_or_lying()` (L102)
- `test_the_start_time_is_the_first_frame_not_the_file_creation()` (L128)
- `test_a_file_that_cannot_be_opened_reports_why_and_does_not_raise()` (L148)
- `test_an_unwritten_track_reports_zero_rather_than_a_plausible_duration()` (L164)
- `test_filenames_pair_with_the_transcript_by_session_id()` (L177)
- `test_two_tracks_are_two_files_and_are_never_mixed()` (L190)
- `stub_transcriber()` (L213)
- `test_the_archive_is_tapped_upstream_of_voice_detection()` (L231)
- `test_stopping_closes_the_wav_before_waiting_on_the_npu()` (L254)
- `test_an_unarmed_session_writes_nothing_and_creates_nothing()` (L293)
- `test_a_writer_that_cannot_open_leaves_capture_running()` (L306)
- `test_participant_clock_tracks_callback_entry_before_vad()` (L323)
- `test_status_without_gap_is_visible_and_resets_at_start()` (L352)
- `test_adc_uses_previous_block_length_and_rebases_after_a_reset()` (L374)

### `tests/unit/test_bench_asr.py` — 47 lines

Benchmark guards that require no model downloads or hardware.

- `tool()` (L10)
- `test_swap_reports_mib()` (L18)
- `test_conversion_pinned_offline()` (L26)
- `test_bad_cached_audio_rejected_before_decode()` (L41)

### `tests/unit/test_bootstrap.py` — 532 lines

Unit tests for the configuration bootstrap.

- `env_file()` (L16)
- `blank_settings()` (L20)
- `test_round_trip_preserves_awkward_values()` (L26)
- `test_blank_field_survives_as_blank_not_the_string_none()` (L44)
- `test_write_drops_keys_the_form_does_not_own()` (L57)
- `test_hf_home_is_derived_not_taken_from_the_caller()` (L69)
- `test_failure_between_temp_write_and_replace_leaves_the_original_intact()` (L81)
- `test_one_root_produces_the_fixed_layout()` (L108)
- `test_equivalent_roots_normalise_to_byte_identical_paths()` (L114)
- `test_tilde_expands_to_the_same_place_as_the_absolute_form()` (L132)
- `test_empty_root_derives_nothing_rather_than_the_filesystem_root()` (L137)
- `test_archive_directory_falls_back_to_the_derived_path()` (L142)
- `test_missing_file_yields_a_blank_form()` (L154)
- `test_empty_file_yields_a_blank_form()` (L160)
- `test_file_without_the_required_key_names_what_is_missing()` (L167)
- `test_bare_key_with_no_value_reads_as_blank()` (L175)
- `test_reset_deletes_only_the_env_file()` (L185)
- `test_inspect_root_reports_an_existing_cache()` (L201)
- `test_cache_size_counts_each_byte_once_despite_symlinks()` (L216)
- `test_inspect_root_of_a_nonexistent_path_reports_empty_and_writable()` (L240)
- `test_changing_a_baked_in_setting_requires_a_restart()` (L248)
- `test_provisional_source_requires_explicit_opt_in_and_restart()` (L270)
- `test_early_preview_requires_captions_and_explicit_opt_in()` (L279)
- `test_preview_agreement_requires_captions_and_explicit_opt_in()` (L290)
- `test_a_revoked_boot_cannot_overwrite_restart_required()` (L301)
- `test_asr_model_warning_names_a_restart_not_a_live_rewarm()` (L319)
- `test_expected_repo_bytes_passes_a_timeout_and_returns_zero_on_failure()` (L327)
- `test_watch_repo_bytes_reports_growth_not_preexisting_cache()` (L343)
- `test_offline_is_entered_after_configuration_not_at_boot()` (L375)
- `test_required_repos_falls_back_to_the_documented_defaults()` (L392)
- `test_default_model_names_are_fully_qualified_repository_ids()` (L403)
- `test_the_download_filter_excludes_formats_this_runtime_cannot_load()` (L414)
- `test_only_the_asr_model_can_block_startup()` (L427)
- `test_is_local_host()` (L457)
- `test_is_local_host_treats_an_unusable_value_as_remote()` (L461)
- `test_enforce_offline_patches_the_loaded_library_not_only_the_environment()` (L472)
- `test_enforce_offline_is_safe_when_the_library_was_never_loaded()` (L501)
- `test_every_settings_field_appears_in_the_env_template()` (L511)
- `test_the_template_does_not_claim_a_count_that_can_drift()` (L527)

### `tests/unit/test_buffer.py` — 402 lines

The dialogue buffer, and the advisor slots it now keeps apart (V24).

- `test_buffer_initialization()` (L18)
- `test_buffer_add_entry_sliding_window()` (L27)
- `test_buffer_get_last_role()` (L43)
- `test_buffer_clear()` (L54)
- `test_a_generated_reply_does_not_overwrite_a_retrieved_cue()` (L68)
- `test_an_unknown_source_raises_rather_than_landing_somewhere()` (L84)
- `test_the_session_log_records_which_kind_produced_each_line()` (L90)
- `test_an_in_flight_slot_shows_but_is_not_logged()` (L103)
- `test_buffer_session_logging()` (L110)
- `test_buffer_concurrency()` (L133)
- `class _FakeState` (L158)
  - `live_captions()`
- `_transcript()` (L167)
- `test_each_turn_is_its_own_block_not_a_newline()` (L184)
- `test_transcript_text_is_escaped()` (L201)
- `test_an_empty_buffer_says_it_is_waiting_rather_than_rendering_nothing()` (L213)
- `test_only_the_most_recent_turns_are_rendered()` (L218)
- `_advisor_renderers()` (L227)
- `_slot()` (L240)
- `test_the_three_kinds_are_rendered_as_three_distinct_cards()` (L246)
- `test_advisor_text_is_escaped()` (L264)
- `test_an_empty_advisor_pane_says_it_is_waiting()` (L273)
- `test_a_live_index_that_matched_nothing_reads_differently_from_a_dead_one()` (L280)
- `test_an_llm_that_declined_reads_differently_from_one_that_failed()` (L293)
- `test_no_advisor_armed_is_stated_rather_than_left_blank()` (L305)
- `test_the_header_says_audio_was_retained_and_where()` (L313)
- `test_the_header_says_so_when_nothing_was_kept()` (L329)
- `test_the_header_carries_a_precise_start_so_timestamps_convert_to_offsets()` (L338)
- `test_the_outcome_is_appended_with_durations_and_any_loss()` (L351)
- `test_a_session_that_never_finishes_still_says_it_was_armed()` (L375)
- `test_live_captions_escape_replace_and_clear_independent_drafts()` (L386)

### `tests/unit/test_capture_metrics.py` — 287 lines

Full-app counters with synthetic callbacks, local temporary WAVs and no devices.

- `track()` (L16)
- `deliver()` (L21)
- `test_playback_is_separate_from_session_and_final_wav()` (L26)
- `test_flags_are_bounded_and_invalid_adc_breaks_continuity()` (L59)
- `test_missing_archive_and_empty_window_are_explicit()` (L75)
- `test_decode_counts_include_rejected_text_and_exclude_warmup()` (L100)
- `test_failed_writer_cannot_hang_stop_with_a_full_queue()` (L112)
- `fake_input()` (L134)
- `test_child_timestamps_survive_a_stalled_reader_and_stop_drains()` (L176)
- `test_worker_never_uses_stale_index_for_missing_device()` (L210)
- `test_worker_loss_is_distinct_from_vad_and_writer_drops()` (L220)
- `test_stop_reaps_a_hung_input_and_joins_the_reader()` (L233)
- `test_start_surfaces_portaudio_open_failure()` (L251)
- `test_transport_overflow_reaches_the_reader_before_stop()` (L262)

### `tests/unit/test_diarize.py` — 258 lines

Voice separation: the label is a fact, the name is a proposal, and they stay apart.

- `test_labels_are_numbered_and_carry_no_identity()` (L19)
- `test_importing_this_module_still_loads_nothing()` (L25)
- `test_running_without_it_installed_says_so_rather_than_raising()` (L48)
- `test_a_line_inside_a_turn_takes_that_voice()` (L60)
- `test_a_line_just_off_a_boundary_still_matches()` (L66)
- `test_a_line_in_a_long_silence_matches_nothing()` (L73)
- `test_a_guess_comes_with_the_evidence_and_the_timestamp()` (L89)
- `test_a_label_with_no_evidence_gets_no_guess()` (L101)
- `test_one_row_per_label_in_first_appearance_order()` (L107)
- `test_the_table_states_that_nothing_has_been_applied()` (L112)
- `test_names_the_transcript_contains_but_no_voice_claims_are_listed_separately()` (L122)
- `test_candidate_names_are_titles_a_hearing_actually_uses()` (L130)
- `test_ordinary_prose_does_not_become_a_candidate_name()` (L137)
- `test_a_preceding_particle_is_not_absorbed_into_the_name()` (L142)
- `test_a_compound_surname_survives()` (L150)
- `test_an_unknown_surname_produces_no_guess_rather_than_a_wrong_one()` (L154)
- `class _Annotation` (L166)
  - `itertracks()`
- `class _DiarizeOutput` (L175)
- `test_the_four_x_dataclass_is_unwrapped()` (L183)
- `test_the_overlapping_field_is_the_fallback_not_the_default()` (L191)
- `test_a_three_x_annotation_still_works()` (L199)
- `test_something_with_no_diarization_is_reported_rather_than_crashing()` (L204)
- `test_a_cloud_pipeline_is_refused_before_it_runs()` (L210)
- `test_a_local_pipeline_is_allowed()` (L229)
- `test_an_unreadable_config_does_not_block_a_good_model()` (L242)
- `test_the_ungated_alternative_is_named_in_the_gated_failure()` (L254)

### `tests/unit/test_global_state_locking.py` — 100 lines

Warm-up must not hold the lock that singleton construction needs.

- `class SlowTranscriber` (L21)
  - `find_device_index()`
  - `resolve_input_device()`
- `fresh_singleton()` (L44)
- `test_warm_up_does_not_block_singleton_construction()` (L59)
- `test_the_construction_lock_and_the_state_lock_are_different_objects()` (L87)
- `test_start_recording_refuses_before_warm_up()` (L93)

### `tests/unit/test_install_pair.py` — 258 lines

Pinned app installation and local adapter tests with synthetic files only.

- `test_unsupported_ids_refused_before_fetch()` (L17)
- `test_staging_and_file_integrity()` (L22)
- `test_wrong_source_pin_and_unsafe_paths_fail_closed()` (L45)
- `test_pinned_speech_requires_opt_in_and_matches_revision()` (L55)
- `apple_process()` (L68)
- `test_apple_preserves_target_and_rejects_glossary()` (L77)
- `test_apple_probes_selected_target_before_start()` (L89)
- `test_apple_turn_error_keeps_helper_alive()` (L103)
- `test_apple_reaps_stuck_helper_once_and_preserves_error()` (L115)
- `test_gguf_rejects_truncated_translation()` (L129)
- `test_gguf_uses_screened_prompt_and_cpu_only()` (L139)
- `test_translator_pins_and_disclosures_match_installer()` (L157)
- `test_pair_refused_before_any_setup()` (L177)
- `test_cpu_loader_requires_exact_source_and_disables_both_forced_switches()` (L189)
- `test_fast_load_and_strict_recheck()` (L202)
- `test_legacy_receipt_upgrade_requires_matching_hashes()` (L240)

### `tests/unit/test_knowledge_store.py` — 229 lines

The Qdrant knowledge collection, and the two migrations traps that fail silently.

- `_vector()` (L23)
- `store()` (L29)
- `_build()` (L37)
- `test_a_built_collection_reports_its_chunks_model_and_metric()` (L44)
- `test_the_distance_metric_is_cosine_and_that_is_read_back_not_assumed()` (L57)
- `test_a_collection_built_with_the_wrong_metric_is_refused_rather_than_scored()` (L72)
- `test_the_embedding_model_is_stored_in_the_collection()` (L93)
- `test_rebuilding_replaces_rather_than_appends()` (L101)
- `test_a_missing_index_says_how_to_build_one()` (L111)
- `test_a_leftover_pickle_is_reported_as_rebuild_me_not_as_never_built()` (L117)
- `test_the_local_collection_lives_beside_the_documents_not_under_the_storage_root()` (L126)
- `test_a_remote_url_selects_the_remote_client_without_a_second_code_path()` (L132)
- `test_a_second_reader_is_told_the_index_is_locked_rather_than_a_generic_failure()` (L140)
- `test_the_compiler_writes_a_queryable_collection()` (L166)
- `test_the_compiler_reports_a_locked_index_instead_of_failing_obscurely()` (L199)

### `tests/unit/test_measure_asr_latency.py` — 52 lines

Unit tests for tools/measure_asr_latency.py helpers (tmp_path only).

- `test_extract_and_summarise()` (L14)
- `test_cli_writes_md()` (L32)

### `tests/unit/test_measure_overlap_turns.py` — 157 lines

Unit tests for tools/measure_overlap_turns.py (tmp_path only).

- `test_merge_unions_overlapping_and_touching_runs()` (L29)
- `test_intersect_finds_only_genuine_simultaneity()` (L38)
- `_turns_file()` (L51)
- `test_load_turns_parses_times_as_floats()` (L60)
- `test_describe_fixture_measures_overlap_as_seconds_not_pairs()` (L67)
- `test_describe_fixture_reports_no_overlap_when_speakers_take_turns()` (L85)
- `_line()` (L97)
- `test_contention_requires_two_roles()` (L101)
- `test_contention_marks_both_sides_of_a_cross_role_collision()` (L111)
- `test_solo_lines_are_not_contended_when_windows_do_not_meet()` (L120)
- `test_early_break_does_not_miss_a_later_overlapping_window()` (L129)
- `test_zero_length_window_never_contends()` (L144)
- `test_stats_reports_n_median_p95_max()` (L154)

### `tests/unit/test_meeting_turns.py` — 30 lines

Validate authored benchmark references and both directions of the meeting set.

- `test_meeting_turns()` (L8)

### `tests/unit/test_microphone_selection.py` — 155 lines

Microphone selection (R26): resolve by name, override the default, never reload the model.

- `devices()` (L29)
- `test_empty_preference_follows_the_system_default()` (L46)
- `test_exact_name_wins_over_substring()` (L51)
- `test_substring_match_survives_a_renamed_device()` (L61)
- `test_unmatched_preference_resolves_to_nothing_not_to_the_default()` (L68)
- `test_no_devices_and_no_default_is_reported_not_guessed()` (L77)
- `class _FakeTranscriber` (L85)
- `test_set_device_changes_only_the_device_fields()` (L97)
- `test_set_device_refuses_while_running()` (L111)
- `test_set_device_to_a_missing_device_reports_it()` (L119)
- `test_mic_device_is_sticky_and_round_trips()` (L129)
- `test_mic_device_does_not_force_a_restart()` (L136)
- `test_mic_device_is_absent_from_a_fresh_env_as_empty_not_missing()` (L150)

### `tests/unit/test_model_search.py` — 219 lines

Whether a configured model still exists, and what the operator is handed when it does not.

- `_stub_hub()` (L19)
- `_no_cache()` (L31)
- `_cached()` (L37)
- `test_the_family_rule_matches_what_resolve_backend_dispatches_on()` (L45)
- `test_a_disqualified_vendor_id_gets_no_backend_of_its_own()` (L52)
- `test_the_removed_family_is_refused_by_name_rather_than_failing_inside_mlx()` (L65)
- `test_the_whisper_family_records_the_files_the_metadata_does_not_expose()` (L82)
- `test_the_requirement_is_no_longer_labelled_a_guess()` (L97)
- `test_a_downloaded_model_needs_no_network_and_outranks_everything()` (L108)
- `test_a_gate_is_a_failure_not_a_warning()` (L119)
- `test_a_missing_repository_is_reported_as_missing()` (L131)
- `test_an_unreachable_hub_is_unknown_rather_than_missing()` (L141)
- `test_availability_can_be_asked_not_to_touch_the_network()` (L152)
- `test_an_empty_model_id_is_answered_rather_than_queried()` (L160)
- `test_the_prompt_states_requirements_rather_than_naming_candidates()` (L167)
- `test_the_prompt_carries_the_constraint_no_hub_field_expresses()` (L177)
- `test_the_prompt_warns_that_the_trap_is_invisible_in_metadata()` (L187)
- `test_the_prompt_asks_the_agent_to_separate_verified_from_assumed()` (L194)
- `test_the_prompt_does_not_claim_its_own_search_is_complete()` (L200)
- `test_an_empty_model_id_still_produces_a_usable_prompt()` (L208)
- `test_the_durable_answer_points_at_the_bake_off_not_at_a_list()` (L216)

### `tests/unit/test_postmeeting.py` — 411 lines

The post-meeting prompt: what an outside agent is told, and what it is warned about.

- `test_every_turn_is_kept_and_non_speech_is_marked_rather_than_deleted()` (L24)
- `test_all_three_parts_use_the_meetings_language_and_traditional_chinese()` (L35)
- `test_the_three_deliverables_are_named_in_order()` (L44)
- `test_the_line_format_is_explained()` (L54)
- `test_the_two_roles_are_explained_as_two_unmixed_tracks()` (L61)
- `test_the_advisor_lines_are_flagged_as_not_speech()` (L69)
- `test_the_known_failure_modes_are_named_with_their_measurements()` (L78)
- `test_speaker_attribution_is_declared_absent_and_forbidden()` (L90)
- `test_the_rules_forbid_inventing_and_forbid_answering()` (L98)
- `test_retained_audio_is_named_rather_than_alluded_to()` (L105)
- `test_no_audio_is_stated_as_a_limit_on_the_answer()` (L117)
- `test_the_block_is_delimited_by_a_stable_marker()` (L125)
- `test_extracting_from_a_file_without_the_marker_returns_nothing()` (L136)
- `test_audio_is_resolved_by_session_id_not_by_sitting_next_to_the_transcript()` (L140)
- `test_building_the_prompt_touches_no_disk_and_needs_no_model()` (L149)
- `class _FakeSt` (L168)
  - `_record()`
  - `code()`
  - `text()`
- `_last_session_renderer()` (L187)
- `_session()` (L209)
- `test_a_finished_session_names_its_transcript_and_the_way_out()` (L214)
- `test_the_extraction_line_is_the_marker_the_file_actually_carries()` (L225)
- `test_a_session_written_before_the_prompt_existed_says_so()` (L236)
- `test_retained_audio_is_named_in_the_panel_too()` (L245)
- `test_nothing_is_shown_before_the_first_session()` (L254)
- `test_the_panel_reads_history_rather_than_the_engine()` (L260)
- `test_the_review_pass_is_not_asked_to_place_participant_titles()` (L275)
- `test_the_transcript_rule_stays_strict()` (L291)
- `test_the_relistened_variant_does_not_promise_wall_clock_or_a_millisecond_header()` (L308)
- `test_the_relistened_variant_does_not_send_the_agent_looking_for_advisor_lines()` (L318)
- `test_the_relistened_variant_states_its_own_flush_not_the_live_one()` (L324)
- `test_the_relistened_variant_says_simplified_characters_are_expected()` (L332)
- `test_the_relistened_variant_does_not_claim_material_is_unrecoverable()` (L340)
- `test_both_variants_still_forbid_inventing_and_relabelling()` (L350)
- `test_the_external_variant_does_not_describe_two_unmixed_tracks()` (L359)
- `test_a_separated_external_recording_does_not_deny_the_separation()` (L380)
- `test_separate_streams_are_not_described_as_one_mixed_role()` (L395)
- `test_the_external_variant_does_not_claim_the_audio_was_never_kept()` (L408)

### `tests/unit/test_private_dirs_untouched.py` — 62 lines

Nothing in the suite may write into the operator's private directories.

- `_snapshot()` (L25)
- `test_no_test_writes_into_the_real_private_directories()` (L36)

### `tests/unit/test_probe_capture.py` — 69 lines

Clock comparison fixtures use independent epochs and one shared arrival window.

- `test_same_window_distinguishes_delivery_loss_from_arrival_jitter()` (L11)
- `test_missing_or_invalid_native_trace_is_inconclusive()` (L29)
- `test_probe_loads_only_in_inference_and_excludes_warmup()` (L34)
- `test_native_channel_normalization()` (L58)

### `tests/unit/test_queue_wait_instrumentation.py` — 210 lines

Queue dwell reporting, and the log-format contract it must not break.

- `test_segment_line_is_invisible_to_every_transcribed_in_parser()` (L57)
- `test_transcribed_in_line_still_parses_and_carries_only_the_text()` (L63)
- `stub_transcriber()` (L74)
- `_run_inference_thread_once()` (L92)
- `test_dwell_is_reported_and_reflects_the_time_actually_waited()` (L121)
- `test_segment_line_is_emitted_even_when_the_filter_drops_the_text()` (L139)
- `test_appended_lock_fields_do_not_break_the_soak_parser()` (L154)
- `test_lock_wait_is_measured_when_the_accelerator_is_already_held()` (L165)
- `test_uncontended_call_reports_no_lock_wait()` (L201)

### `tests/unit/test_rag_gate.py` — 289 lines

Arming an advisor slot is a per-meeting choice — disarming it must actually stop it.

- `GlobalState()` (L26)
- `_run_worker_briefly()` (L41)
- `_started()` (L52)
- `test_disarming_retrieval_leaves_no_advisor_at_all()` (L83)
- `test_the_worker_does_nothing_when_no_slot_is_armed()` (L96)
- `test_an_armed_pipeline_receives_the_utterance_and_the_bounded_transcript()` (L106)
- `test_only_the_participant_track_reaches_the_advisor()` (L124)
- `test_published_advice_lands_in_the_slot_its_source_names()` (L137)
- `_armed()` (L155)
- `test_arming_retention_gives_each_track_its_own_file()` (L165)
- `test_an_unarmed_session_passes_no_path_at_all()` (L183)
- `test_arming_without_a_directory_records_nothing_and_says_so()` (L192)
- `test_the_session_record_is_told_what_was_armed()` (L204)
- `test_stopping_writes_the_outcome_including_dropped_blocks()` (L215)
- `test_every_session_ends_with_a_post_meeting_prompt()` (L242)
- `test_the_prompt_names_the_retained_audio_when_there_is_some()` (L254)
- `test_the_prompt_says_so_when_nothing_was_kept()` (L268)
- `test_stop_records_participant_loss_even_without_retention()` (L278)

### `tests/unit/test_relisten.py` — 562 lines

Re-listening: segmentation, the timebase, the vocabulary, and what the output declares.

- `class _Vad` (L26)
  - `is_speech()`
- `_tone()` (L33)
- `_silence()` (L37)
- `_write()` (L41)
- `test_what_retention_wrote_is_what_this_reads_back()` (L51)
- `test_a_file_that_is_not_mono_sixteen_bit_is_refused_rather_than_converted()` (L62)
- `test_a_missing_file_is_reported_rather_than_raising()` (L78)
- `test_a_pause_shorter_than_the_flush_no_longer_splits_a_sentence()` (L84)
- `test_a_real_gap_still_separates_two_utterances()` (L94)
- `test_unbroken_speech_is_capped_rather_than_growing_without_bound()` (L103)
- `test_noise_shorter_than_the_floor_is_not_an_utterance()` (L112)
- `test_a_segment_reports_where_in_the_track_it_started()` (L117)
- `test_each_track_start_is_read_back_so_the_merge_is_not_a_guess()` (L147)
- `test_a_transcript_without_an_audio_section_yields_no_starts()` (L159)
- `test_the_vocabulary_comes_from_this_meeting_not_the_knowledge_base()` (L167)
- `test_the_vocabulary_excludes_the_post_meeting_prompt()` (L178)
- `test_an_unreadable_transcript_yields_no_vocabulary_rather_than_raising()` (L191)
- `stub_asr()` (L198)
- `test_a_run_writes_a_new_file_and_leaves_the_live_transcript_alone()` (L232)
- `test_the_harvested_vocabulary_is_handed_to_the_decoder_as_its_prompt()` (L247)
- `test_biasing_can_be_declined_and_then_nothing_is_prepended()` (L264)
- `test_the_output_says_when_the_tracks_could_not_be_aligned()` (L277)
- `test_two_tracks_are_merged_on_their_own_recorded_starts()` (L291)
- `test_the_output_declares_that_speakers_were_not_separated()` (L310)
- `test_the_output_carries_the_same_post_meeting_prompt()` (L324)
- `test_a_session_with_no_audio_is_refused_with_a_reason()` (L337)
- `test_an_unreadable_track_is_reported_per_track_and_does_not_abort_the_rest()` (L346)
- `test_the_appended_prompt_describes_the_relistened_file_not_the_live_one()` (L362)
- `test_vocabulary_keeps_the_order_it_was_given_and_drops_blanks_and_repeats()` (L383)
- `test_an_explicit_vocabulary_replaces_the_harvested_one_and_is_printed()` (L391)
- `test_a_blank_vocabulary_still_harvests_a_retained_session()` (L412)
- `test_an_external_file_states_the_vocabulary_and_does_not_invent_two_tracks()` (L423)
- `test_an_external_file_without_vocabulary_is_unbiased()` (L454)
- `test_an_external_recording_without_an_output_path_is_refused()` (L467)
- `test_a_diarized_external_file_does_not_tell_the_agent_separation_never_happened()` (L473)
- `test_streams_of_one_file_share_a_timebase_and_keep_stream_order()` (L491)
- `test_a_loop_is_folded_and_the_turn_is_kept()` (L515)
- `test_a_backtick_in_the_vocabulary_writes_nothing()` (L540)
- `test_an_unloadable_model_is_reported_and_writes_nothing()` (L549)

### `tests/unit/test_relisten_file.py` — 435 lines

The command that re-listens to a file this application never captured.

- `_require_ffmpeg()` (L24)
- `_pcm()` (L31)
- `_pretend_ffmpeg()` (L39)
- `_settings()` (L44)
- `test_an_unknown_stream_count_is_refused_before_settings_are_read()` (L59)
- `test_a_missing_file_is_refused_before_any_settings_are_read()` (L75)
- `test_a_stereo_file_is_downmixed_to_the_wav_relisten_reads()` (L86)
- `test_say_aiff_converts_to_the_wav_relisten_reads()` (L104)
- `test_two_audio_streams_reach_relisten_as_two_tracks()` (L120)
- `test_labels_must_name_each_stream()` (L168)
- `test_a_backtick_in_the_vocabulary_is_refused_before_settings_are_read()` (L183)
- `test_diarize_help_does_not_claim_the_command_installs_it()` (L198)
- `test_the_command_hands_the_vocabulary_to_relisten_and_does_not_diarize()` (L207)
- `test_diarize_when_asked_targets_the_only_track()` (L261)
- `test_a_missing_model_does_not_convert_or_download()` (L285)
- `test_an_unconfigured_machine_stops_before_offline_or_conversion()` (L300)
- `_stub_one_stream()` (L316)
- `test_out_naming_a_file_writes_that_file()` (L336)
- `test_out_that_is_already_a_directory_names_the_file_inside_it()` (L350)
- `test_out_ending_in_a_slash_is_a_directory_even_when_it_does_not_exist()` (L362)
- `test_out_file_creates_a_missing_parent_and_does_not_become_a_directory()` (L376)
- `test_out_naming_an_existing_file_keeps_it_and_writes_a_numbered_one()` (L391)
- `test_out_naming_a_fresh_file_is_used_unnumbered()` (L407)
- `test_out_naming_the_input_is_refused_and_the_recording_is_untouched()` (L417)

### `tests/unit/test_repetition.py` — 112 lines

Loops the recogniser got stuck on, folded after re-listen. The turn is not this module's

- `test_a_repeated_phrase_is_dropped_when_the_segment_is_only_the_loop()` (L16)
- `test_a_repeated_syllable_is_dropped_when_the_segment_is_only_the_loop()` (L23)
- `test_a_repeated_name_with_a_connector_is_dropped_when_it_is_the_whole_segment()` (L28)
- `test_a_loop_inside_a_sentence_keeps_one_copy_and_the_surrounding_words()` (L34)
- `test_agreement_of_three_characters_stays()` (L40)
- `test_a_longer_run_of_the_same_character_is_a_loop()` (L47)
- `test_what_people_say_is_not_folded()` (L73)
- `test_each_threshold_folds_at_its_boundary_and_not_one_below()` (L84)
- `test_a_syllable_tiling_folds_at_five_repeats_and_not_four()` (L91)
- `test_whisper_decode_options_pass_the_repetition_gates()` (L96)

### `tests/unit/test_replay_pair.py` — 368 lines

Pair replay tests over synthetic frames and stub engines. No native models or devices.

- `test_public_path_must_stay_inside_fixtures()` (L14)
- `replay_asr()` (L30)
- `test_pair_replay_times_both_tracks_and_preserves_language()` (L45)
- `test_gate_skips_and_failures_are_not_hidden()` (L93)
- `test_pacer_skips_only_idle_remainder_and_preserves_overlapping_arrivals()` (L111)
- `test_boundary_matches_silence_and_duration_limits()` (L129)
- `test_fast_cer_agrees_with_original_metric()` (L139)
- `test_replay_reuses_verified_installations_only()` (L151)
- `test_replay_refuses_private_or_disqualified_pair()` (L172)
- `test_span_includes_short_pauses_and_resets_after_rejection_and_cap()` (L181)
- `test_source_metrics_include_revisions_and_exclude_text()` (L205)
- `test_changed_counts_deletions_and_replacements_but_not_insertions()` (L232)
- `test_agreement_compares_complete_words()` (L239)
- `test_agreement_retracts_and_resets_without_losing_edits()` (L249)
- `test_replay_keeps_preview_times_on_their_own_segment()` (L292)
- `test_only_whisper_previews_are_greedy()` (L340)

### `tests/unit/test_screen_speech.py` — 55 lines

Exercise benchmark contracts without external services, weights or audio hardware.

- `test_probe_refuses_missing_english()` (L12)
- `test_resource_units_and_peak()` (L17)
- `test_pinned_fetch_checks_existing_bytes_and_revision()` (L31)
- `test_fetch_refuses_cache_escape()` (L49)

### `tests/unit/test_screen_translation.py` — 56 lines

Translation row reporting without model imports, native assets or network access.

- `test_authored_sentences_include_reference_and_keyword_diagnostics()` (L11)
- `test_glossary_hits_count_repeats_and_exclude_shadowed_pair()` (L25)
- `test_apple_keeps_one_installed_session_and_does_not_send_glossary()` (L33)
- `test_apple_missing_assets_block_without_substitution()` (L50)

### `tests/unit/test_soak_capture_dwell.py` — 90 lines

Unit tests for the queue-dwell report in tools/soak_capture.py (no audio, no devices).

- `line()` (L28)
- `test_parses_role_queue_and_inference_from_a_real_line()` (L35)
- `test_ignores_the_transcribed_line_so_the_denominator_stays_every_segment()` (L46)
- `test_survives_a_truncated_final_line()` (L54)
- `test_overlapping_windows_on_different_roles_are_contended()` (L61)
- `test_same_role_overlap_is_not_contention()` (L68)
- `test_disjoint_windows_are_solo_even_on_different_roles()` (L76)
- `test_contention_is_read_from_inference_not_from_the_dwell()` (L83)

### `tests/unit/test_summarize_pairs.py` — 72 lines

Deterministic pair reports from invented measurements, with no audio or weights.

- `row()` (L9)
- `test_partial_read_safe_output_and_unfinished_final_write()` (L22)
- `test_full_matrix_is_ordered_and_uses_strict_decimal_limit()` (L38)
- `test_dominance_requires_accuracy_resources_latency_meaning_and_both_coverages()` (L56)
- `test_rejects_repeated_or_incompatible_trials()` (L66)

### `tests/unit/test_system_audio.py` — 209 lines

Participant-track backend selection and helper lifecycle (R1, R5, R6, R7, R25, R39).

- `never_touch_portaudio()` (L23)
- `fake_helper()` (L30)
- `test_capability_is_decided_without_looking_for_the_device()` (L55)
- `test_a_missing_helper_is_a_reason_not_a_crash()` (L66)
- `test_a_helper_that_is_not_executable_is_reported_distinctly()` (L73)
- `test_an_old_macos_names_the_floor()` (L82)
- `test_the_tap_wins_where_it_is_possible()` (L92)
- `test_blackhole_is_the_fallback_and_says_why()` (L98)
- `test_no_backend_at_all_is_a_reported_state()` (L106)
- `test_blackhole_lookup_survives_an_unavailable_audio_stack()` (L115)
- `test_start_returns_what_the_helper_published()` (L124)
- `test_a_helper_that_reports_failure_raises_rather_than_returning_none()` (L134)
- `test_a_helper_that_dies_silently_raises()` (L144)
- `test_a_helper_that_emits_garbage_raises()` (L150)
- `test_stop_is_idempotent_and_safe_when_nothing_ran()` (L156)
- `test_starting_twice_is_refused()` (L162)
- `test_a_published_device_that_never_appears_is_a_failure_not_a_silent_session()` (L172)
- `test_wait_for_device_gives_up_rather_than_hanging_start()` (L189)
- `test_wait_for_device_tolerates_enumeration_failing_mid_wait()` (L196)

### `tests/unit/test_text_filters.py` — 111 lines

Boundary tests for the anti-hallucination filter.

- `test_acceptable_phrase_matching()` (L34)
- `test_acceptable_len_boundary()` (L38)
- `test_every_blacklisted_phrase_is_dropped_bare()` (L46)
- `test_every_blacklisted_phrase_survives_inside_real_speech()` (L52)
- `test_normalize_phrase_is_not_used_to_alter_stored_text()` (L58)
- `test_the_blacklist_is_empty_until_something_is_measured()` (L65)
- `test_only_the_length_guard_remains()` (L84)
- `test_short_noise_reaches_the_buffer_on_purpose()` (L94)
- `test_only_a_lone_punctuation_mark_is_removed()` (L109)

### `tests/unit/test_transcriber_feed_wav.py` — 132 lines

WAV feed path for V52 lab inject (no mic device required).

- `tone_wav()` (L18)
- `test_feed_wav_enqueues_frames()` (L27)
- `class FakeClock` (L65)
  - `monotonic()`
  - `sleep()`
  - `do_frame_work()`
- `_feed_with_clock()` (L84)
- `test_realtime_pacing_absorbs_per_frame_work_instead_of_adding_it()` (L106)
- `test_falling_far_behind_resyncs_and_says_so_rather_than_sprinting()` (L121)

### `tests/unit/test_translation.py` — 1527 lines

Optional bilingual subtitles, phase 1 core (`docs/decisions/0017`, `docs/design/bilingual-subtitles-v1.md`).

- `class Clock` (L35)
  - `advance()`
- `wait_for()` (L46)
- `class Backend` (L55)
  - `translate()`
  - `close()`
- `say()` (L89)
- `env()` (L96)
- `settings()` (L102)
- `_stop_every_worker()` (L111)
- `worker_for()` (L118)
- `_worker_for()` (L126)
- `add_turn()` (L133)
- `entry()` (L137)
- `test_script_class()` (L155)
- `test_the_gate_table()` (L182)
- `test_the_gate_takes_no_probability()` (L188)
- `test_the_gate_is_deterministic()` (L195)
- `test_translation_is_off_by_default_and_the_target_defaults_to_traditional_chinese()` (L202)
- `test_an_unknown_target_is_refused()` (L209)
- `test_settings_are_read_only_for_the_session()` (L214)
- `test_participant_is_default_and_speaker_needs_its_own_switch()` (L220)
- `test_the_session_key_is_not_a_dotenv_setting()` (L228)
- `test_there_is_no_external_translation_code_or_key_in_v1()` (L237)
- `test_empty_registry_explains_unavailable_backend()` (L245)
- `test_glossary_parsing_reports_bad_lines_and_keeps_good_ones()` (L254)
- `test_glossary_is_capped_at_fifty_pairs()` (L261)
- `test_the_glossary_goes_into_the_instruction_as_json_and_nowhere_else()` (L273)
- `test_turn_ids_restart_each_session_and_empty_text_adds_nothing()` (L286)
- `test_a_new_turn_starts_off_with_the_translation_fields_empty()` (L295)
- `test_a_new_session_on_a_reused_buffer_cannot_be_hit_by_the_old_sessions_turn_ids()` (L303)
- `test_the_session_check_is_per_entry_not_just_per_buffer()` (L328)
- `test_clear_keeps_the_counter_so_a_late_result_cannot_land_on_a_newer_turn()` (L340)
- `test_set_translation_refuses_an_evicted_turn_and_a_wrong_session()` (L358)
- `test_set_translation_touches_no_file()` (L368)
- `_normalise()` (L382)
- `test_meeting_file_and_formatted_dialogue_are_identical_with_translation_filled()` (L387)
- `test_streaming_updates_carry_the_whole_text_so_far_and_end_in_done()` (L409)
- `test_partial_text_is_visible_mid_stream_and_not_trimmed_until_done()` (L424)
- `test_a_non_streaming_backend_is_exactly_one_update_then_done()` (L448)
- `test_empty_deltas_are_ignored_and_an_all_empty_translation_is_an_error()` (L460)
- `test_a_backend_exception_is_an_error_status_with_no_exception_text_anywhere()` (L474)
- `test_a_non_string_delta_is_an_error()` (L491)
- `test_a_runaway_translation_is_capped()` (L500)
- `test_an_error_never_constructs_or_calls_a_second_backend()` (L516)
- `_stalling()` (L530)
- `test_first_token_deadline_fires_on_a_next_that_never_returns()` (L539)
- `test_idle_deadline_fires_after_a_delta_and_clears_the_partial()` (L557)
- `test_empty_deltas_do_not_reset_the_first_token_deadline()` (L574)
- `test_total_deadline_fires_even_when_every_gap_is_short()` (L596)
- `test_a_delayed_eof_is_judged_by_the_idle_deadline()` (L613)
- `test_a_stuck_backend_costs_one_pump_thread_not_one_per_turn()` (L628)
- `test_the_pump_recovers_when_the_stuck_call_finally_returns()` (L656)
- `test_stop_discards_the_queue_and_nothing_writes_afterwards()` (L685)
- `test_backend_close_is_never_concurrent_with_an_active_call()` (L703)
- `test_an_idle_worker_closes_its_backend_exactly_once_on_stop()` (L719)
- `test_a_late_result_from_a_previous_session_is_discarded_and_the_stream_closed()` (L731)
- `test_a_turn_that_ages_out_mid_stream_stops_the_stream_and_writes_nothing_elsewhere()` (L757)
- `_filled()` (L779)
- `test_a_new_participant_turn_evicts_the_oldest_queued_speaker_turn()` (L790)
- `test_a_new_participant_turn_with_no_speaker_queued_evicts_the_oldest()` (L800)
- `test_a_new_speaker_turn_never_evicts_a_participant_turn()` (L809)
- `test_a_new_speaker_turn_evicts_the_oldest_queued_speaker_turn()` (L818)
- `test_the_queue_depth_is_four_and_the_in_flight_turn_is_not_in_it()` (L827)
- `test_submit_never_blocks_the_caller_even_with_a_wedged_backend()` (L847)
- `make_service()` (L865)
- `test_the_service_records_language_and_script_and_queues_only_pending_turns()` (L874)
- `test_an_unarmed_role_is_recorded_as_excluded_and_never_queued()` (L899)
- `test_a_turn_id_of_none_is_ignored()` (L914)
- `test_logs_carry_ids_statuses_and_timings_and_nothing_else()` (L922)
- `test_the_module_loads_no_model_package()` (L964)
- `test_a_plain_string_return_is_one_delta_not_one_per_character()` (L973)
- `test_a_flood_of_empty_deltas_is_not_forwarded_and_cannot_grow_the_queue()` (L990)
- `test_the_results_queue_is_bounded_and_a_cancelled_run_does_not_pin_the_pump()` (L1020)
- `test_a_non_empty_flood_ends_when_the_supervisor_gives_up()` (L1036)
- `test_started_is_taken_before_the_pump_can_stamp_a_delta()` (L1062)
- `_close_every_companion()` (L1088)
- `companion_for()` (L1103)
- `read()` (L1110)
- `test_companion_path_sits_beside_the_canonical_file()` (L1115)
- `test_the_header_names_the_provenance_the_target_and_the_track_scope()` (L1120)
- `test_create_never_overwrites_an_existing_file()` (L1135)
- `test_a_finished_turn_is_on_disk_before_anything_else_happens()` (L1143)
- `test_entries_are_in_arrival_order_and_a_finished_turn_waits_behind_an_open_one()` (L1156)
- `test_every_status_has_an_english_note_and_a_source_line()` (L1170)
- `test_source_is_verbatim_and_a_multiline_translation_stays_quoted()` (L1191)
- `test_complete_is_first_wins_and_unknown_turns_are_ignored()` (L1202)
- `test_close_settles_open_turns_as_stopped_and_refuses_later_writes()` (L1214)
- `test_a_write_failure_is_contained_generic_and_does_not_raise()` (L1228)
- `svc_with_companion()` (L1253)
- `test_the_companion_lists_every_turn_of_both_tracks_with_a_status_each()` (L1262)
- `test_a_turn_still_open_at_stop_gets_stopped_in_the_file_and_on_screen()` (L1285)
- `test_a_turn_that_leaves_the_window_mid_translation_is_recorded_as_evicted()` (L1311)
- `test_a_failed_translation_is_recorded_without_breaking_the_rest()` (L1337)
- `stalled_disk()` (L1351)
- `test_callers_never_wait_on_a_stalled_disk()` (L1367)
- `test_the_asr_side_call_on_turn_does_not_touch_the_disk_or_wait_for_it()` (L1385)
- `test_completion_is_durable_before_stop_not_only_at_stop()` (L1408)
- `test_written_turns_release_their_text()` (L1418)
- `test_stop_waits_a_bounded_time_for_a_stalled_disk_and_then_abandons_the_rest()` (L1429)
- `test_the_listing_filter_excludes_only_the_bilingual_copy()` (L1451)
- `test_eval_fixtures_follow_the_gate()` (L1462)
- `test_capable_backend_gets_one_whole_mixed_turn()` (L1479)
- `test_mixed_turns_fail_closed()` (L1507)
- `test_simplified_target_gate_instruction_and_companion()` (L1518)

### `tests/unit/test_translation_wiring.py` — 1102 lines

Where the translation track meets the rest of the product: the transcriber, `GlobalState`, the

- `wait_for()` (L34)
- `class FakeBackend` (L43)
  - `translate()`
  - `close()`
- `audio_stack()` (L56)
- `test_the_backend_keeps_the_language_code_whisper_already_returned()` (L73)
- `class _Buf` (L86)
  - `add_entry()`
- `_transcriber()` (L97)
- `_run_once()` (L108)
- `test_the_listener_gets_role_turn_text_language_and_duration()` (L120)
- `test_with_no_listener_the_transcript_path_is_what_it_was()` (L130)
- `test_a_listener_that_raises_cannot_lose_the_line_and_its_message_is_not_logged()` (L138)
- `test_a_rejected_turn_never_reaches_the_listener()` (L154)
- `state()` (L169)
- `_threads()` (L187)
- `test_translation_off_means_no_thread_no_backend_and_no_listener()` (L191)
- `test_a_session_that_asks_without_a_backend_still_starts_and_says_why()` (L203)
- `test_a_backend_that_fails_to_build_cannot_fail_start()` (L216)
- `test_an_armed_session_translates_a_turn_end_to_end_and_never_writes_it()` (L226)
- `test_stop_joins_the_worker_releases_the_backend_and_returns_to_off()` (L260)
- `test_the_next_meeting_starts_off_again()` (L274)
- `test_the_session_id_is_the_buffers_so_late_results_cannot_cross_meetings()` (L286)
- `test_worker_start_failure_releases_unclaimed_resources()` (L294)
- `_fail_at()` (L325)
- `test_a_start_that_fails_after_the_backend_was_built_releases_it()` (L338)
- `test_a_failed_start_settles_the_companion_for_a_turn_already_heard()` (L362)
- `test_a_cleanup_failure_does_not_replace_the_original_exception()` (L383)
- `app_env()` (L412)
- `_preflight()` (L436)
- `_choose_installed_translator()` (L443)
- `test_with_no_local_model_the_panel_says_so_and_offers_no_switch()` (L454)
- `test_with_a_backend_the_switch_is_off_by_default_and_the_rest_waits_for_it()` (L465)
- `test_a_bad_glossary_line_is_reported_and_start_is_still_available()` (L487)
- `test_pressing_start_clears_the_choices_and_writes_nothing_about_translation_to_dotenv()` (L495)
- `test_arming_from_inputs_is_off_unless_the_switch_is_on()` (L514)
- `_render()` (L525)
- `test_a_translated_turn_shows_the_source_then_a_labelled_escaped_second_line()` (L554)
- `test_each_status_has_its_own_english_chip_and_no_translation_block()` (L568)
- `test_off_and_already_target_render_exactly_the_single_verbatim_track()` (L574)
- `test_an_error_chip_may_carry_the_short_reason_escaped()` (L581)
- `_history()` (L594)
- `_drive_one_session()` (L598)
- `_canonical()` (L614)
- `test_translation_off_creates_no_bilingual_file()` (L622)
- `test_a_request_without_a_backend_creates_no_bilingual_file()` (L627)
- `test_an_enabled_session_writes_the_copy_and_leaves_the_canonical_file_byte_identical()` (L634)
- `test_logs_never_contain_a_translation_or_the_source_of_a_translated_turn()` (L664)
- `test_the_post_meeting_prompt_is_still_source_only()` (L679)
- `test_reset_leaves_the_bilingual_copy_alone()` (L690)
- `test_a_copy_that_cannot_be_created_costs_the_copy_not_the_session()` (L706)
- `test_a_copy_that_fails_mid_meeting_never_touches_transcription()` (L723)
- `test_a_turn_open_at_stop_is_settled_in_the_file()` (L751)
- `test_the_stopped_and_evicted_chips_say_so()` (L774)
- `test_menu_requires_explicit_local_choice_and_never_substitutes()` (L783)
- `test_selected_apple_install_appears_without_a_glossary()` (L808)
- `test_pair_over_budget_refused_for_the_actual_warmed_speech_model()` (L835)
- `test_over_budget_preflight_explains_refusal_and_leaves_start_enabled()` (L847)
- `test_programmatic_factory_refuses_pair_without_replacing_either_model()` (L859)
- `test_isolation_uses_one_window_and_only_suppresses_speaker()` (L874)
- `test_isolation_refuses_injection_before_start()` (L905)
- `test_isolation_poll_is_opt_in_and_independent_of_capture()` (L914)
- `test_headless_playback_bounds_one_player_even_on_failure()` (L924)
- `test_only_final_source_reaches_the_record_advisor_prompt_and_copy()` (L948)
- `test_preview_obeys_gate_and_opt_in()` (L1006)
- `test_first_preview_keeps_regular_gate_checks()` (L1040)
- `test_busy_decoder_and_other_tracks_pending_final_skip_preview()` (L1065)

### `tests/unit/test_voice_gate.py` — 251 lines

The gate that decides what never reaches the record.

- `_reset_module_state()` (L22)
- `test_the_gate_is_off_unless_it_is_turned_on()` (L34)
- `test_the_ways_an_operator_might_write_yes()` (L44)
- `test_the_floor_falls_back_rather_than_raising_on_nonsense()` (L50)
- `test_an_empty_model_id_uses_the_ungated_default()` (L58)
- `test_a_missing_package_transcribes_everything()` (L67)
- `test_a_pipeline_that_raises_mid_segment_transcribes_that_segment()` (L74)
- `test_a_load_failure_is_recorded_once_and_not_retried_per_segment()` (L85)
- `_real_import_that_fails_for_pyannote()` (L104)
- `_pipeline_returning()` (L120)
- `test_speech_above_the_floor_is_transcribed()` (L127)
- `test_a_transient_below_the_floor_is_not()` (L132)
- `test_speech_split_across_pauses_is_summed_not_maximised()` (L139)
- `test_silence_produces_no_timeline_and_is_rejected()` (L147)
- `_run_processing_with()` (L154)
- `test_a_rejected_segment_never_reaches_the_inference_queue()` (L193)
- `test_an_accepted_segment_is_queued_as_before()` (L200)
- `test_with_the_gate_off_nothing_is_screened_even_if_it_would_reject()` (L204)
- `test_an_unavailable_gate_reports_itself_as_not_live()` (L212)
- `test_a_gate_that_rejects_silence_is_live()` (L220)
- `test_a_pipeline_that_calls_silence_speech_is_not_trusted_as_live()` (L228)
- `test_the_probe_is_two_seconds_at_the_rate_it_was_given()` (L235)

## `tools/`

### `tools/analyze_soak_contention.py` — 203 lines

Does a second track actually slow inference, or does the label just select slow segments?

- `attach_accepted_text()` (L64)
- `median_ratio()` (L90)
- `relabelled_after_shift()` (L98)
- `band_table()` (L116)
- `main()` (L141)

### `tools/asr_bakeoff.py` — 750 lines

CLI ASR bake-off harness for R37 / R8 / R10 / latency (STATE 7.2).

- `_prefer_homebrew_ssl_bundle()` (L27)
- `_boot_hf_home()` (L81)
- `vad_speech_segments()` (L119)
- `backend_kind_for()` (L171)
- `resolve_qwen_backend()` (L186)
- `make_transcribe_fn()` (L197)
- `class ResourceSampler` (L260)
  - `_sample()`
  - `_loop()`
  - `_mlx_peak_mb()`
  - `_mlx_reset_peak()`
  - `summary()`
- `codeswitch_through_vad()` (L348)
- `evaluate_candidate()` (L381)
- `_cs_str()` (L478)
- `_range_str()` (L489)
- `format_table()` (L498)
- `write_results()` (L532)
- `toolchain_fingerprint()` (L545)
- `fixture_fingerprint()` (L568)
- `main()` (L588)

### `tools/build_conversation_fixture.py` — 226 lines

Build a two-track conversation fixture with an exact reference timeline.

- `class TrackWriter` (L49)
  - `append()`
  - `append_silence()`
  - `close()`
- `_to_int16()` (L73)
- `build()` (L90)
- `main()` (L210)

### `tools/check_state.py` — 160 lines

Checks that the requirement documents still hold together.

- `read()` (L49)
- `decision_records()` (L54)
- `main()` (L63)

### `tools/derive_hallucination_list.py` — 119 lines

Derive the hallucination list from measured output instead of guessing it.

- `load()` (L46)
- `by_bucket()` (L51)
- `derive()` (L59)
- `main()` (L78)

### `tools/diarize_runner.py` — 119 lines

Run speaker diarization in the pinned venv, and print turns as JSON on stdout.

- `_prepare_caches()` (L45)
- `_allow_known_pickle_globals()` (L57)
- `main()` (L79)

### `tools/evaluate_text_filters.py` — 186 lines

What does a text-side filter remove, and what does it destroy? Scored on already-collected data.

- `foreign_script_chars()` (L80)
- `is_repetitive()` (L95)
- `make_filters()` (L116)
- `main()` (L144)

### `tools/fetch_nonspeech_fixtures.py` — 119 lines

Prepare pinned ASCEND speech and quiet backgrounds. No network during evaluation.

- `prepare()` (L17)
- `environmental()` (L59)
- `backgrounds()` (L82)

### `tools/fetch_real_fixtures.py` — 135 lines

Build speech fixtures from a public corpus instead of macOS TTS.

- `_resample_linear()` (L39)
- `_write_wav()` (L53)
- `fetch()` (L68)
- `main()` (L116)

### `tools/fetch_screen_model.py` — 104 lines

Fetch a single pinned public benchmark artifact. No app configuration or model code.

- `destination()` (L51)
- `verify()` (L60)
- `fetch()` (L70)

### `tools/gen_asr_fixtures.py` — 299 lines

Synthesize ASR bake-off fixtures under fixtures/asr/ (gitignored WAVs).

- `_sine()` (L29)
- `_silence()` (L34)
- `_mix()` (L38)
- `_noise()` (L50)
- `gen_layered_tones()` (L55)
- `gen_noise_bed()` (L74)
- `gen_single_chimes()` (L86)
- `gen_glass_cascade()` (L103)
- `gen_click_burst()` (L121)
- `gen_typing_run()` (L136)
- `_pick_zh_voice()` (L140)
- `_say_to_wav()` (L166)
- `_tts_fallback_tone_speech()` (L191)
- `write_speech_clip()` (L201)
- `maybe_skip()` (L209)
- `main()` (L213)

### `tools/gen_filemap.py` — 152 lines

Generates FILEMAP.md: a mechanical inventory of the repo's Python surface.

- `find_python_files()` (L35)
- `summarize()` (L47)
- `render()` (L81)
- `main()` (L124)

### `tools/gen_v52_prompt_audio.py` — 204 lines

Build a reusable V52 / 7.3 prompt audio fixture.

- `_silence()` (L58)
- `_say_line_to_samples()` (L62)
- `build_tts()` (L78)
- `teleprompter_record()` (L95)
- `play()` (L139)
- `print_script()` (L154)
- `main()` (L160)

### `tools/hf_curl_place.py` — 67 lines

Populate a Hugging Face cache entry with curl, because Python cannot reach the Hub here.

- `curl()` (L34)

### `tools/install_cpu_loader.py` — 73 lines

Build the optional pinned CPU-only GGUF loader in the active app virtual environment.

- `cpu_config()` (L24)
- `prepare()` (L34)
- `main()` (L46)

### `tools/install_pair.py` — 147 lines

Prepare reviewed app models under the operator's chosen storage root, without selecting them.

- `lookup()` (L27)
- `check_source()` (L42)
- `whisper()` (L63)
- `stage()` (L78)
- `install()` (L97)
- `model_home()` (L113)
- `main()` (L126)

### `tools/isolate_capture.py` — 47 lines

Run one archived full-engine playback without a browser or a second reader.

- `main()` (L10)

### `tools/measure_asr_latency.py` — 258 lines

Parse ASR inference latencies from a captured log and summarise for V52 / 7.3.

- `extract_latencies_ms()` (L32)
- `percentile()` (L36)
- `summarise()` (L51)
- `format_row()` (L75)
- `load_path()` (L85)
- `watch_resources()` (L90)
- `main()` (L117)

### `tools/measure_biasing.py` — 224 lines

Does decoder biasing still recover rare proper nouns, now that the mechanism has changed?

- `all_terms()` (L92)
- `build_clips()` (L101)
- `prompts_for()` (L118)
- `recovered()` (L129)
- `main()` (L134)

### `tools/measure_decode_thresholds.py` — 284 lines

Can Whisper's decoding thresholds buy back R37, and what does that cost on speech?

- `make_fn()` (L81)
- `nonspeech_segments()` (L101)
- `synthetic_segments()` (L115)
- `score_arm()` (L129)
- `_range()` (L203)
- `main()` (L212)

### `tools/measure_dual_track.py` — 159 lines

Measure what a second capture track costs, without a second capture device.

- `class LatencyCollector` (L38)
  - `emit()`
  - `summary()`
- `run_arm()` (L66)
- `main()` (L111)

### `tools/measure_overlap_turns.py` — 378 lines

What two tracks cost at the pace people actually speak, and what overlap does to it.

- `load_turns()` (L72)
- `load_events()` (L84)
- `merge()` (L97)
- `intersect()` (L108)
- `describe_fixture()` (L124)
- `label_contention()` (L146)
- `stats()` (L175)
- `row()` (L187)
- `contamination()` (L193)
- `main()` (L237)

### `tools/measure_segmentation.py` — 285 lines

Does letting speech segments grow beat flushing them at 0.4 s of silence?

- `load_samples()` (L54)
- `segment_by_silence()` (L70)
- `segment_by_window()` (L114)
- `reference_buckets()` (L151)
- `main()` (L165)

### `tools/measure_speaker_leakage.py` — 256 lines

On speakers, how much of the far party lands in the Operator track — with ground truth this time.

- `class CollectingBuffer` (L68)
  - `add_entry()`
- `bucket_reference()` (L85)
- `reference_text()` (L95)
- `set_volume()` (L105)
- `main()` (L122)

### `tools/measure_tap_stream.py` — 134 lines

Measure what actually arrives when PortAudio opens the system-audio tap.

- `start_helper()` (L36)
- `find_device()` (L54)
- `measure()` (L67)
- `main()` (L107)

### `tools/measure_vad_gate.py` — 183 lines

Would a neural VAD in front of the decoder stop the false lines? The stage nobody searched.

- `bucket_for()` (L64)
- `segments()` (L77)
- `main()` (L98)

### `tools/npu_lock_trial.py` — 370 lines

Trial: does `NPU_LOCK` still have to exist? Protocol in `fixtures/asr/NPU_LOCK_TRIAL.md`.

- `emit()` (L48)
- `run_child()` (L53)
- `load_turns()` (L170)
- `run_arm()` (L179)
- `decile_drift()` (L243)
- `score_against_reference()` (L258)
- `compare_content()` (L280)
- `main()` (L303)

### `tools/prepare_asr_candidate.py` — 39 lines

Explicit benchmark-only prefetch and offline conversion, one public candidate per call.

- `prepare()` (L16)

### `tools/probe_advisor.py` — 231 lines

Turn V94's "both failures are reachable" into a rate, unattended.

- `wait_for_server()` (L111)
- `classify()` (L125)
- `main()` (L134)

### `tools/probe_capture.py` — 165 lines

Compare simultaneous HAL and PortAudio delivery during identical local playback.

- `timeline()` (L19)
- `compare()` (L39)
- `pipeline()` (L52)
- `measure()` (L83)
- `main()` (L135)

### `tools/probe_music.py` — 208 lines

Does music — especially music with a voice in it — become an utterance? The V41 question.

- `parse_annotations()` (L73)
- `collect_clips()` (L95)
- `main()` (L131)

### `tools/probe_nonspeech_real.py` — 399 lines

R37 on non-speech that is not a synthesized tone. The measurement behind V60, and now V71.

- `segments_for()` (L62)
- `control_speech()` (L74)
- `build_inputs()` (L84)
- `group_of()` (L93)
- `bucket_of()` (L117)
- `summarise()` (L130)
- `main()` (L241)

### `tools/probe_rag_cues.py` — 266 lines

Does a retrieval cue fire when it should, and stay quiet when it should not?

- `real_speech_negatives()` (L94)
- `build_temp_index()` (L115)
- `main()` (L137)

### `tools/probe_rag_positives.py` — 283 lines

The positive half of the retrieval threshold, on questions nobody here wrote.

- `load_corpus()` (L48)
- `main()` (L79)

### `tools/probe_ui_flow.py` — 226 lines

Drive the real application through Start, a fed transcript, and Stop.

- `main()` (L69)

### `tools/relisten_file.py` — 297 lines

Re-listen to any audio or video file, not only a session this application retained.

- `output_path()` (L49)
- `destination()` (L65)
- `_same_file()` (L102)
- `_unused()` (L111)
- `audio_stream_count()` (L125)
- `track_labels()` (L142)
- `convert()` (L163)
- `parse_args()` (L176)
- `main()` (L202)

### `tools/replay_pair.py` — 517 lines

Replay a public WAV through one offline speech and subtitle pair on macOS.

- `public_file()` (L27)
- `class StampedQueue` (L38)
  - `busy()`
  - `put()`
  - `get()`
  - `drain()`
- `class Sink` (L108)
  - `add()`
  - `set_translation()`
  - `drain()`
- `class Track` (L148)
  - `set_provisional()`
  - `add_entry()`
- `class Backend` (L170)
  - `translate()`
  - `close()`
- `class Boundary` (L184)
  - `closes()`
- `class Pacer` (L201)
  - `dispatch()`
- `busy()` (L216)
- `feed()` (L226)
- `make_decoder()` (L272)
- `installed_pair()` (L288)
- `replay()` (L306)
- `cer()` (L343)
- `words()` (L369)
- `changed()` (L376)
- `revision_counts()` (L391)
- `source_metrics()` (L406)
- `summarize()` (L423)
- `run()` (L450)

### `tools/rescore_leakage_micro.py` — 115 lines

Rescore every stored speaker-leak run with a micro-average, from disk. No measurement.

- `micro_average()` (L36)
- `main()` (L67)

### `tools/score_real_fixtures.py` — 207 lines

Score ASR candidates against real recorded speech with published ground truth.

- `normalise()` (L36)
- `cer()` (L43)
- `load_refs()` (L59)
- `score()` (L71)
- `main()` (L106)

### `tools/screen_speech.py` — 168 lines

One offline ASR screen per fresh process, using 80 published ASCEND clips.

- `command()` (L21)
- `swap()` (L25)
- `peak_bytes()` (L31)
- `class ResourceMonitor` (L39)
  - `sample()`
  - `finish()`
- `decoder()` (L79)
- `screen()` (L104)
- `speech_probe()` (L151)

### `tools/screen_translation.py` — 213 lines

Screen one installed translation candidate offline. Review meaning from the output rows.

- `fixtures()` (L21)
- `class Apple` (L34)
  - `read()`
  - `peak()`
  - `close()`
- `seq2seq()` (L73)
- `load()` (L111)
- `evaluate()` (L150)
- `screen()` (L187)

### `tools/soak_capture.py` — 527 lines

Run capture for an hour through the real device path, and report whether it degrades.

- `newest_log()` (L125)
- `parse_segments()` (L131)
- `mark_contended()` (L153)
- `sample_memory()` (L166)
- `main()` (L175)

### `tools/summarize_pairs.py` — 205 lines

Summarize offline pair JSONL without publishing utterances, host names or file paths.

- `number()` (L22)
- `validate()` (L28)
- `read_rows()` (L58)
- `table()` (L88)
- `exceptions()` (L117)
- `metrics()` (L143)
- `dominates()` (L153)
- `pareto()` (L160)
- `render()` (L186)

### `tools/verify_capture_end_to_end.py` — 135 lines

Run the capture pipeline for real, once, and report what came out.

- `synthesize()` (L47)
- `main()` (L61)

### `tools/verify_repeat_sessions.py` — 115 lines

Start and stop capture several times in one process, and check the later sessions still work.

- `main()` (L38)
