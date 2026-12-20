"""AI Agent tab: Hugging Face Qwen3-VL gameplay reader, GPU policy trainer, and goal-seeking runner."""

from __future__ import annotations

import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..ai_agent import (
    AICapabilities,
    GameplayAIAgent,
    analyze_demo_with_hf_vlm,
    analyze_demo_with_ollama_vlm,
    detect_ai_capabilities,
    has_trained_model,
    train_policy_on_demo,
)
from ..ai_recorder import (
    DemoAnalysis,
    GameplayRecorder,
    delete_demonstration,
    list_demonstrations,
)
from ..config import ConfigStore
from ..hf_vlm import HF_VLM_PRESETS, SHARED_HF_VLM


class AIAgentTab(QWidget):
    """UI for recording gameplay demonstrations, reading them with Hugging Face VLM, and running AI."""

    ai_activity_changed = Signal(str)  # "idle", "watching", "training", "running"

    _sig_caps = Signal(object)
    _sig_rec_progress = Signal(int, float)
    _sig_rec_finished = Signal(str, object)
    _sig_train_progress = Signal(int, int, float, str)
    _sig_train_done = Signal(bool, str)
    _sig_agent_status = Signal(str)
    _sig_agent_state = Signal(bool)
    _sig_vlm_status = Signal(str)
    _sig_vlm_done = Signal(str)
    _sig_observation = Signal(str)

    def __init__(
        self,
        store: ConfigStore,
        recorder: GameplayRecorder,
        agent: GameplayAIAgent,
    ) -> None:
        super().__init__()
        self.store = store
        self.recorder = recorder
        self.agent = agent
        self._caps = AICapabilities()
        self._current_game_name = "Roblox Game"
        self._training = False
        self._analyzing_vlm = False
        self._demos: list[tuple[str, DemoAnalysis]] = []

        self._sig_caps.connect(self._apply_capabilities)
        self._sig_rec_progress.connect(self._on_rec_progress)
        self._sig_rec_finished.connect(self._on_rec_finished)
        self._sig_train_progress.connect(self._on_train_progress)
        self._sig_train_done.connect(self._on_train_done)
        self._sig_agent_status.connect(self._on_agent_status)
        self._sig_agent_state.connect(self._on_agent_state)
        self._sig_vlm_status.connect(self._on_agent_status)
        self._sig_vlm_done.connect(self._on_vlm_done)
        self._sig_observation.connect(self._append_log)

        self._build_ui()
        self.refresh_demos()
        self._probe_hardware_async()

    def set_current_game_name(self, name: str) -> None:
        if name:
            self._current_game_name = name

    def handle_rec_progress(self, frames: int, elapsed: float) -> None:
        self._sig_rec_progress.emit(frames, elapsed)

    def handle_rec_finished(self, stem: str, analysis: DemoAnalysis) -> None:
        self._sig_rec_finished.emit(stem, analysis)

    def handle_rec_observation(self, text: str) -> None:
        self._sig_observation.emit(text)

    def handle_agent_status(self, msg: str) -> None:
        self._sig_agent_status.emit(msg)
        self._sig_observation.emit(msg)

    def handle_agent_state(self, running: bool) -> None:
        self._sig_agent_state.emit(running)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 4, 6, 8)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(4, 2, 6, 4)
        root.setSpacing(8)

        s = self.store.settings

        # --- Card 1: Optional GPU & Hugging Face VLM Model Setup ---
        gpu_card = QFrame()
        gpu_card.setObjectName("Card")
        gpu_lay = QVBoxLayout(gpu_card)
        gpu_lay.setContentsMargins(10, 8, 10, 8)
        gpu_lay.setSpacing(6)

        gpu_hdr = QHBoxLayout()
        self.gpu_chk = QCheckBox("Allow GPU Usage (Optional AI Acceleration)")
        self.gpu_chk.setChecked(s.ai_gpu_enabled)
        self.gpu_chk.toggled.connect(self._on_ai_settings_changed)
        gpu_hdr.addWidget(self.gpu_chk, 1)

        self.hw_badge = QLabel("Checking GPU...")
        self.hw_badge.setObjectName("MutedLabel")
        gpu_hdr.addWidget(self.hw_badge)
        gpu_lay.addLayout(gpu_hdr)

        backend_row = QHBoxLayout()
        backend_row.addWidget(QLabel("Engine:"))
        self.backend_combo = QComboBox()
        self.backend_combo.addItem("Hugging Face VLM (Best Understanding)", "hf_vlm")
        self.backend_combo.addItem("PyTorch CUDA Neural Policy (Fast 5 FPS)", "pytorch_cuda")
        self.backend_combo.addItem("Ollama Vision Model", "ollama_vlm")
        self.backend_combo.addItem("Lightweight CPU Imitation", "cpu_imitation")
        idx = self.backend_combo.findData(s.ai_backend)
        if idx >= 0:
            self.backend_combo.setCurrentIndex(idx)
        self.backend_combo.currentIndexChanged.connect(self._on_ai_settings_changed)
        backend_row.addWidget(self.backend_combo, 1)
        gpu_lay.addLayout(backend_row)

        hf_row = QHBoxLayout()
        hf_row.addWidget(QLabel("Model:"))
        self.hf_model_combo = QComboBox()
        self.hf_model_combo.setEditable(True)
        self.hf_model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        for repo_id, label in HF_VLM_PRESETS:
            self.hf_model_combo.addItem(label, repo_id)
        for custom_m in s.ai_custom_models:
            if custom_m and self.hf_model_combo.findData(custom_m) < 0:
                self.hf_model_combo.addItem(f"Custom: {custom_m}", custom_m)
        hf_idx = self.hf_model_combo.findData(s.ai_hf_model)
        if hf_idx >= 0:
            self.hf_model_combo.setCurrentIndex(hf_idx)
        elif s.ai_hf_model:
            self.hf_model_combo.setEditText(s.ai_hf_model)
        self.hf_model_combo.currentIndexChanged.connect(self._on_ai_settings_changed)
        self.hf_model_combo.editTextChanged.connect(self._on_ai_settings_changed)
        hf_row.addWidget(self.hf_model_combo, 1)

        self.browse_model_btn = QPushButton("Browse...")
        self.browse_model_btn.setToolTip("Select your own local Hugging Face / PyTorch model folder")
        self.browse_model_btn.clicked.connect(self._browse_local_model)
        hf_row.addWidget(self.browse_model_btn)

        self.quant4_chk = QCheckBox("4-bit")
        self.quant4_chk.setChecked(s.ai_hf_4bit)
        self.quant4_chk.setToolTip("Runs 8B models in ~6.5 GB VRAM on 16GB GPUs so Roblox stays smooth")
        self.quant4_chk.toggled.connect(self._on_ai_settings_changed)
        hf_row.addWidget(self.quant4_chk)

        self.free_vram_btn = QPushButton("Free VRAM")
        self.free_vram_btn.setToolTip("Unload the Hugging Face model from GPU memory")
        self.free_vram_btn.clicked.connect(self._unload_vram)
        hf_row.addWidget(self.free_vram_btn)
        gpu_lay.addLayout(hf_row)

        root.addWidget(gpu_card)

        # --- Card 2: Step 1 — Watch & Record Gameplay ---
        obs_card = QFrame()
        obs_card.setObjectName("Card")
        obs_lay = QVBoxLayout(obs_card)
        obs_lay.setContentsMargins(10, 8, 10, 8)
        obs_lay.setSpacing(6)

        obs_title = QLabel("1. Teach AI (Watch Your Gameplay)")
        obs_title.setObjectName("SectionTitle")
        obs_lay.addWidget(obs_title)

        obs_row1 = QHBoxLayout()
        self.demo_name_input = QLineEdit()
        self.demo_name_input.setPlaceholderText("Demo name (e.g. Build & Collect Loop)")
        obs_row1.addWidget(self.demo_name_input, 1)

        self.watch_btn = QPushButton("Watch Me Play")
        self.watch_btn.setObjectName("PrimaryBtn")
        self.watch_btn.clicked.connect(self._toggle_watch)
        obs_row1.addWidget(self.watch_btn)
        obs_lay.addLayout(obs_row1)

        self.goal_input = QLineEdit()
        self.goal_input.setPlaceholderText("Optional goal hint (e.g. Hire builders, collect money, upgrade)")
        self.goal_input.setText(s.ai_goal_prompt)
        self.goal_input.editingFinished.connect(self._on_ai_settings_changed)
        obs_lay.addWidget(self.goal_input)

        obs_row2 = QHBoxLayout()
        obs_row2.addWidget(QLabel("Capture FPS:"))
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 30)
        self.fps_spin.setSuffix(" FPS")
        self.fps_spin.setValue(max(1, min(30, int(s.ai_capture_fps))))
        self.fps_spin.valueChanged.connect(self._on_ai_settings_changed)
        obs_row2.addWidget(self.fps_spin)

        self.roblox_only_chk = QCheckBox("Roblox only")
        self.roblox_only_chk.setChecked(s.ai_roblox_only)
        self.roblox_only_chk.toggled.connect(self._on_ai_settings_changed)
        obs_row2.addWidget(self.roblox_only_chk)

        obs_row2.addStretch(1)
        self.watch_status_lbl = QLabel("Ready to observe")
        self.watch_status_lbl.setObjectName("MutedLabel")
        obs_row2.addWidget(self.watch_status_lbl)
        obs_lay.addLayout(obs_row2)

        root.addWidget(obs_card)

        # --- Card 3: Step 2 — Deep VLM Reading, Training & Autonomous Playback ---
        run_card = QFrame()
        run_card.setObjectName("Card")
        run_lay = QVBoxLayout(run_card)
        run_lay.setContentsMargins(10, 8, 10, 8)
        run_lay.setSpacing(6)

        run_title = QLabel("2. Understand & Run Goal-Seeking AI")
        run_title.setObjectName("SectionTitle")
        run_lay.addWidget(run_title)

        demo_row = QHBoxLayout()
        self.demo_combo = QComboBox()
        self.demo_combo.currentIndexChanged.connect(self._on_demo_selected)
        demo_row.addWidget(self.demo_combo, 1)

        self.vlm_btn = QPushButton("Analyze Gameplay (GPU)")
        self.vlm_btn.setObjectName("PrimaryBtn")
        self.vlm_btn.setToolTip("Uses Qwen3-VL on your GPU to read your gameplay frames, UI text, keys, and reward loop")
        self.vlm_btn.clicked.connect(self._run_vlm_analysis)
        demo_row.addWidget(self.vlm_btn)

        self.del_demo_btn = QPushButton("Delete")
        self.del_demo_btn.setObjectName("CloseBtn")
        self.del_demo_btn.clicked.connect(self._delete_selected_demo)
        demo_row.addWidget(self.del_demo_btn)
        run_lay.addLayout(demo_row)

        self.analysis_lbl = QLabel(
            "Record a 15-45s clip with 'Watch Me Play', then click 'Analyze Gameplay (GPU)' so Qwen3-VL reads what you are doing and what it rewards."
        )
        self.analysis_lbl.setObjectName("MutedLabel")
        self.analysis_lbl.setWordWrap(True)
        run_lay.addWidget(self.analysis_lbl)

        self.train_bar = QProgressBar()
        self.train_bar.setRange(0, 100)
        self.train_bar.setValue(0)
        self.train_bar.setFixedHeight(8)
        self.train_bar.setTextVisible(False)
        self.train_bar.hide()
        run_lay.addWidget(self.train_bar)

        thresh_row = QHBoxLayout()
        self.thresh_lbl = QLabel(f"Fast Policy Sensitivity: {int(s.ai_action_threshold * 100)}%")
        self.thresh_lbl.setObjectName("MutedLabel")
        thresh_row.addWidget(self.thresh_lbl)
        self.thresh_slider = QSlider(Qt.Orientation.Horizontal)
        self.thresh_slider.setRange(25, 75)
        self.thresh_slider.setValue(int(s.ai_action_threshold * 100))
        self.thresh_slider.valueChanged.connect(self._on_ai_settings_changed)
        thresh_row.addWidget(self.thresh_slider, 1)
        run_lay.addLayout(thresh_row)

        btn_row = QHBoxLayout()
        self.train_btn = QPushButton("Train Fast Policy")
        self.train_btn.clicked.connect(self._start_training)
        btn_row.addWidget(self.train_btn, 1)

        self.run_btn = QPushButton("Run AI Agent")
        self.run_btn.setObjectName("SuccessBtn")
        self.run_btn.clicked.connect(self._toggle_agent)
        btn_row.addWidget(self.run_btn, 1)
        run_lay.addLayout(btn_row)

        self.live_status_lbl = QLabel("Idle | Press F8 anytime to Stop AI")
        self.live_status_lbl.setObjectName("MutedLabel")
        self.live_status_lbl.setWordWrap(True)
        run_lay.addWidget(self.live_status_lbl)

        log_hdr = QLabel("Live AI Vision & Understanding Log")
        log_hdr.setObjectName("SectionTitle")
        run_lay.addWidget(log_hdr)

        self.obs_log = QPlainTextEdit()
        self.obs_log.setReadOnly(True)
        self.obs_log.setMaximumBlockCount(120)
        self.obs_log.setFixedHeight(96)
        self.obs_log.setPlaceholderText("While recording or running AI, live observations of what the AI sees and understands appear here...")
        run_lay.addWidget(self.obs_log)

        root.addWidget(run_card)
        root.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _probe_hardware_async(self) -> None:
        def _worker() -> None:
            caps = detect_ai_capabilities()
            self._sig_caps.emit(caps)

        threading.Thread(target=_worker, name="DetectAICaps", daemon=True).start()

    def _apply_capabilities(self, caps: AICapabilities) -> None:
        self._caps = caps
        if caps.cuda_available:
            short_gpu = caps.gpu_name.replace("NVIDIA GeForce ", "")
            vlm_tag = " + HF VLM" if caps.hf_vlm_available else ""
            self.hw_badge.setText(f"{short_gpu} ({caps.vram_gb}GB){vlm_tag}")
            self.hw_badge.setStyleSheet("color: #86EFAC; font-size: 11px; font-weight: 600;")
        elif caps.torch_installed:
            self.hw_badge.setText("CPU PyTorch")
        else:
            self.hw_badge.setText("CPU Mode (run install_gpu.bat for GPU)")
        self._on_demo_selected()

    def _append_log(self, text: str) -> None:
        if not text:
            return
        self.obs_log.appendPlainText(text)

    def _selected_hf_model_id(self) -> str:
        idx = self.hf_model_combo.currentIndex()
        txt = self.hf_model_combo.currentText().strip()
        if idx >= 0 and self.hf_model_combo.itemText(idx) == txt:
            data = self.hf_model_combo.itemData(idx)
            if data:
                return str(data)
        return txt or "Qwen/Qwen3-VL-8B-Instruct"

    def _browse_local_model(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Local Model Folder")
        if not folder:
            return
        if folder not in self.store.settings.ai_custom_models:
            self.store.settings.ai_custom_models.append(folder)
        if self.hf_model_combo.findData(folder) < 0:
            self.hf_model_combo.addItem(f"Local: {folder}", folder)
        self.hf_model_combo.setCurrentIndex(self.hf_model_combo.findData(folder))
        self._on_ai_settings_changed()

    def _on_ai_settings_changed(self) -> None:
        s = self.store.settings
        s.ai_gpu_enabled = self.gpu_chk.isChecked()
        s.ai_backend = self.backend_combo.currentData() or "hf_vlm"
        s.ai_hf_model = self._selected_hf_model_id()
        s.ai_hf_4bit = self.quant4_chk.isChecked()
        s.ai_capture_fps = int(self.fps_spin.value())
        s.ai_roblox_only = self.roblox_only_chk.isChecked()
        s.ai_action_threshold = round(self.thresh_slider.value() / 100.0, 2)
        s.ai_goal_prompt = self.goal_input.text().strip()
        self.thresh_lbl.setText(f"Fast Policy Sensitivity: {self.thresh_slider.value()}%")
        self.store.save()

    def _unload_vram(self) -> None:
        if self.agent.is_running:
            self.agent.stop()
        SHARED_HF_VLM.unload()
        self.live_status_lbl.setText("Unloaded Hugging Face model from GPU VRAM.")

    def _selected_demo_stem(self) -> str | None:
        data = self.demo_combo.currentData()
        return str(data) if data else None

    def refresh_demos(self, select_stem: str | None = None) -> None:
        current = select_stem or self._selected_demo_stem()
        self._demos = list_demonstrations()
        self.demo_combo.blockSignals(True)
        self.demo_combo.clear()
        for stem, analysis in self._demos:
            tags = []
            if analysis.vlm_analysis:
                tags.append("Analyzed")
            if has_trained_model(stem):
                tags.append("Trained")
            badge = f" [{'/'.join(tags)}]" if tags else ""
            label = f"{analysis.demo_name} ({analysis.game_name}, {analysis.duration_sec}s){badge}"
            self.demo_combo.addItem(label, stem)
            if stem == current:
                self.demo_combo.setCurrentIndex(self.demo_combo.count() - 1)
        if self.demo_combo.count() == 0:
            self.demo_combo.addItem("No gameplay demos recorded yet", "")
        self.demo_combo.blockSignals(False)
        self._on_demo_selected()

    def _on_demo_selected(self) -> None:
        stem = self._selected_demo_stem()
        has_demo = bool(stem)
        busy = self._training or self._analyzing_vlm or self.agent.is_running
        self.train_btn.setEnabled(has_demo and not busy and self._caps.torch_installed)
        self.run_btn.setEnabled(has_demo and not self._training and not self._analyzing_vlm)
        self.del_demo_btn.setEnabled(has_demo and not busy)
        self.vlm_btn.setEnabled(has_demo and not busy and (self._caps.hf_vlm_available or bool(self._caps.ollama_vision_models)))

        if not stem:
            self.analysis_lbl.setText(
                "Record a 15-45s clip with 'Watch Me Play', then click 'Analyze Gameplay (GPU)' so Qwen3-VL reads your actions and goals."
            )
            return

        for s, analysis in self._demos:
            if s == stem:
                if analysis.vlm_analysis:
                    self.analysis_lbl.setText(analysis.vlm_analysis)
                else:
                    self.analysis_lbl.setText(analysis.goal_summary)
                break

    def _toggle_watch(self) -> None:
        if self.recorder.is_recording:
            self.recorder.stop()
            self.watch_btn.setText("Watch Me Play")
            self.watch_status_lbl.setText("Saving & indexing gameplay frames...")
            return

        if self.agent.is_running:
            self.agent.stop()

        name = self.demo_name_input.text().strip() or f"{self._current_game_name} Method"
        self.watch_btn.setText("Stop Watching")
        self.watch_btn.setObjectName("DangerBtn")
        self.watch_btn.style().unpolish(self.watch_btn)
        self.watch_btn.style().polish(self.watch_btn)
        self.watch_status_lbl.setText("Focus Roblox and play normally...")
        self.ai_activity_changed.emit("watching")

        self.recorder.start(
            demo_name=name,
            game_name=self._current_game_name,
            fps=int(self.fps_spin.value()),
            roblox_only=self.roblox_only_chk.isChecked(),
        )

    def _on_rec_progress(self, frames: int, elapsed: float) -> None:
        self.watch_status_lbl.setText(f"Watching: {frames} frames ({elapsed:.0f}s)")

    def _on_rec_finished(self, stem: str, analysis: DemoAnalysis) -> None:
        self.watch_btn.setText("Watch Me Play")
        self.watch_btn.setObjectName("PrimaryBtn")
        self.watch_btn.style().unpolish(self.watch_btn)
        self.watch_btn.style().polish(self.watch_btn)
        self.ai_activity_changed.emit("idle")

        if not stem or analysis.frame_count == 0:
            self.watch_status_lbl.setText("No Roblox frames captured (make sure Roblox is focused).")
            return

        self.demo_name_input.clear()
        self.watch_status_lbl.setText(f"Saved {analysis.frame_count} frames ({analysis.duration_sec}s)")
        self.refresh_demos(select_stem=stem)

    def _run_vlm_analysis(self) -> None:
        stem = self._selected_demo_stem()
        if not stem or self._analyzing_vlm:
            return
        if not self.gpu_chk.isChecked():
            self.live_status_lbl.setText("Check 'Allow GPU Usage' above so Qwen3-VL can analyze your gameplay on GPU.")
            return

        self._analyzing_vlm = True
        self.vlm_btn.setEnabled(False)
        self.run_btn.setEnabled(False)
        self.ai_activity_changed.emit("training")
        s = self.store.settings
        goal_hint = self.goal_input.text().strip()

        def _worker() -> None:
            try:
                if self._caps.hf_vlm_available:
                    text = analyze_demo_with_hf_vlm(
                        stem,
                        model_id=s.ai_hf_model,
                        use_gpu=s.ai_gpu_enabled,
                        use_4bit=s.ai_hf_4bit,
                        goal_hint=goal_hint,
                        on_status=lambda m: self._sig_vlm_status.emit(m),
                    )
                elif self._caps.ollama_vision_models:
                    text = analyze_demo_with_ollama_vlm(
                        stem, self._caps.ollama_vision_models[0], goal_hint=goal_hint
                    )
                else:
                    text = "Hugging Face transformers not installed. Run install_gpu.bat."
                self._sig_vlm_done.emit(text)
            except Exception as exc:
                self._sig_vlm_done.emit(f"Gameplay VLM analysis failed: {exc}")

        threading.Thread(target=_worker, name="HFVLMAnalyzeWorker", daemon=True).start()

    def _on_vlm_done(self, text: str) -> None:
        self._analyzing_vlm = False
        self.analysis_lbl.setText(text)
        self.live_status_lbl.setText("Gameplay analysis ready — click 'Run AI Agent' to perform the goal.")
        self.ai_activity_changed.emit("idle")
        self.refresh_demos(select_stem=self._selected_demo_stem())

    def _start_training(self) -> None:
        stem = self._selected_demo_stem()
        if not stem or self._training:
            return
        if not self._caps.torch_installed:
            self.live_status_lbl.setText("PyTorch not installed. Run install_gpu.bat for GPU training.")
            return

        self._training = True
        self.train_btn.setEnabled(False)
        self.run_btn.setEnabled(False)
        self.train_bar.setValue(5)
        self.train_bar.show()
        use_gpu = self.gpu_chk.isChecked()
        self.live_status_lbl.setText("Training fast neural policy on GPU...")
        self.ai_activity_changed.emit("training")

        def _worker() -> None:
            try:
                _ckpt, msg = train_policy_on_demo(
                    stem,
                    use_gpu=use_gpu,
                    epochs=35,
                    on_progress=lambda ep, tot, loss, dev: self._sig_train_progress.emit(ep, tot, loss, dev),
                )
                self._sig_train_done.emit(True, msg)
            except Exception as exc:
                self._sig_train_done.emit(False, f"Training failed: {exc}")

        threading.Thread(target=_worker, name="AITrainWorker", daemon=True).start()

    def _on_train_progress(self, ep: int, total: int, loss: float, dev: str) -> None:
        pct = int((ep / max(1, total)) * 100)
        self.train_bar.setValue(pct)
        self.live_status_lbl.setText(f"Training on {dev}: epoch {ep}/{total} (loss {loss:.3f})")

    def _on_train_done(self, ok: bool, msg: str) -> None:
        self._training = False
        self.train_bar.hide()
        self.live_status_lbl.setText(msg)
        self.ai_activity_changed.emit("idle")
        self.refresh_demos(select_stem=self._selected_demo_stem())

    def _toggle_agent(self) -> None:
        if self.agent.is_running:
            self.agent.stop()
            return
        stem = self._selected_demo_stem()
        if not stem:
            return
        if self.recorder.is_recording:
            self.recorder.stop()

        s = self.store.settings
        if s.ai_backend == "hf_vlm" and not s.ai_gpu_enabled:
            self.live_status_lbl.setText("Enable 'Allow GPU Usage' above to run Hugging Face Qwen3-VL on your GPU.")
            return

        self.agent.start(
            file_stem=stem,
            use_gpu=s.ai_gpu_enabled,
            backend=s.ai_backend,
            hf_model=s.ai_hf_model,
            hf_4bit=s.ai_hf_4bit,
            ollama_model=s.ai_ollama_model,
            fps=s.ai_capture_fps,
            threshold=s.ai_action_threshold,
            roblox_only=s.ai_roblox_only,
            goal_prompt=s.ai_goal_prompt,
        )

    def _on_agent_status(self, msg: str) -> None:
        self.live_status_lbl.setText(msg)

    def _on_agent_state(self, running: bool) -> None:
        if running:
            self.run_btn.setText("Stop AI Agent")
            self.run_btn.setObjectName("DangerBtn")
            self.watch_btn.setEnabled(False)
            self.train_btn.setEnabled(False)
            self.vlm_btn.setEnabled(False)
            self.ai_activity_changed.emit("running")
        else:
            self.run_btn.setText("Run AI Agent")
            self.run_btn.setObjectName("SuccessBtn")
            self.watch_btn.setEnabled(True)
            self._on_demo_selected()
            self.ai_activity_changed.emit("idle")
        self.run_btn.style().unpolish(self.run_btn)
        self.run_btn.style().polish(self.run_btn)

    def _delete_selected_demo(self) -> None:
        stem = self._selected_demo_stem()
        if not stem:
            return
        if self.agent.is_running:
            self.agent.stop()
        delete_demonstration(stem)
        self.refresh_demos()
