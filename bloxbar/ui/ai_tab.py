"""AI Agent tab: optional GPU gameplay observer, outcome analyzer, trainer, and goal-seeking runner."""

from __future__ import annotations

import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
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
    load_demonstration,
)
from ..config import ConfigStore


class AIAgentTab(QWidget):
    """UI for recording gameplay demonstrations, training on GPU, and running the AI agent."""

    ai_activity_changed = Signal(str)  # "idle", "watching", "training", "running"

    _sig_caps = Signal(object)
    _sig_rec_progress = Signal(int, float)
    _sig_rec_finished = Signal(str, object)
    _sig_train_progress = Signal(int, int, float, str)
    _sig_train_done = Signal(bool, str)
    _sig_agent_status = Signal(str)
    _sig_agent_state = Signal(bool)
    _sig_vlm_done = Signal(str)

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
        self._demos: list[tuple[str, DemoAnalysis]] = []

        self._sig_caps.connect(self._apply_capabilities)
        self._sig_rec_progress.connect(self._on_rec_progress)
        self._sig_rec_finished.connect(self._on_rec_finished)
        self._sig_train_progress.connect(self._on_train_progress)
        self._sig_train_done.connect(self._on_train_done)
        self._sig_agent_status.connect(self._on_agent_status)
        self._sig_agent_state.connect(self._on_agent_state)
        self._sig_vlm_done.connect(self._on_vlm_done)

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

    def handle_agent_status(self, msg: str) -> None:
        self._sig_agent_status.emit(msg)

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

        # --- Card 1: Optional GPU & Engine Setup ---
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
        self.backend_combo.addItem("Auto (GPU Policy → CPU)", "auto")
        self.backend_combo.addItem("PyTorch CUDA Neural Policy", "pytorch_cuda")
        self.backend_combo.addItem("Ollama Vision Goal-Seeker", "ollama_vlm")
        self.backend_combo.addItem("Lightweight CPU Imitation", "cpu_imitation")
        idx = self.backend_combo.findData(s.ai_backend)
        if idx >= 0:
            self.backend_combo.setCurrentIndex(idx)
        self.backend_combo.currentIndexChanged.connect(self._on_ai_settings_changed)
        backend_row.addWidget(self.backend_combo, 1)

        backend_row.addWidget(QLabel("VLM:"))
        self.ollama_combo = QComboBox()
        self.ollama_combo.addItem("(None detected)", "")
        self.ollama_combo.currentIndexChanged.connect(self._on_ai_settings_changed)
        backend_row.addWidget(self.ollama_combo, 1)
        gpu_lay.addLayout(backend_row)

        root.addWidget(gpu_card)

        # --- Card 2: Step 1 — Watch & Analyze Gameplay ---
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
        self.demo_name_input.setPlaceholderText("Demo name (e.g. Auto Farm Loop)")
        obs_row1.addWidget(self.demo_name_input, 1)

        self.watch_btn = QPushButton("👁 Watch Me Play")
        self.watch_btn.setObjectName("PrimaryBtn")
        self.watch_btn.clicked.connect(self._toggle_watch)
        obs_row1.addWidget(self.watch_btn)
        obs_lay.addLayout(obs_row1)

        self.goal_input = QLineEdit()
        self.goal_input.setPlaceholderText("Optional goal description (e.g. Collect coins and interact with E)")
        self.goal_input.setText(s.ai_goal_prompt)
        self.goal_input.editingFinished.connect(self._on_ai_settings_changed)
        obs_lay.addWidget(self.goal_input)

        obs_row2 = QHBoxLayout()
        obs_row2.addWidget(QLabel("Sample FPS:"))
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(2, 8)
        self.fps_spin.setValue(s.ai_capture_fps)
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

        # --- Card 3: Step 2 — Analysis, GPU Training & Autonomous Playback ---
        run_card = QFrame()
        run_card.setObjectName("Card")
        run_lay = QVBoxLayout(run_card)
        run_lay.setContentsMargins(10, 8, 10, 8)
        run_lay.setSpacing(6)

        run_title = QLabel("2. Train & Run Goal-Seeking AI")
        run_title.setObjectName("SectionTitle")
        run_lay.addWidget(run_title)

        demo_row = QHBoxLayout()
        self.demo_combo = QComboBox()
        self.demo_combo.currentIndexChanged.connect(self._on_demo_selected)
        demo_row.addWidget(self.demo_combo, 1)

        self.vlm_btn = QPushButton("VLM Explain")
        self.vlm_btn.setToolTip("Use local Ollama vision model to explain gameplay & reward loop")
        self.vlm_btn.clicked.connect(self._run_vlm_analysis)
        demo_row.addWidget(self.vlm_btn)

        self.del_demo_btn = QPushButton("✕")
        self.del_demo_btn.setObjectName("CloseBtn")
        self.del_demo_btn.setFixedWidth(26)
        self.del_demo_btn.setToolTip("Delete selected gameplay demo")
        self.del_demo_btn.clicked.connect(self._delete_selected_demo)
        demo_row.addWidget(self.del_demo_btn)
        run_lay.addLayout(demo_row)

        self.analysis_lbl = QLabel("Record a short 15–60s gameplay clip above so the AI can learn your actions and goal.")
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
        self.thresh_lbl = QLabel(f"Action Sensitivity: {int(s.ai_action_threshold * 100)}%")
        self.thresh_lbl.setObjectName("MutedLabel")
        thresh_row.addWidget(self.thresh_lbl)
        self.thresh_slider = QSlider(Qt.Orientation.Horizontal)
        self.thresh_slider.setRange(25, 75)
        self.thresh_slider.setValue(int(s.ai_action_threshold * 100))
        self.thresh_slider.valueChanged.connect(self._on_ai_settings_changed)
        thresh_row.addWidget(self.thresh_slider, 1)
        run_lay.addLayout(thresh_row)

        btn_row = QHBoxLayout()
        self.train_btn = QPushButton("⚡ Train on GPU")
        self.train_btn.setObjectName("PrimaryBtn")
        self.train_btn.clicked.connect(self._start_training)
        btn_row.addWidget(self.train_btn, 1)

        self.run_btn = QPushButton("▶ Run AI Agent")
        self.run_btn.setObjectName("SuccessBtn")
        self.run_btn.clicked.connect(self._toggle_agent)
        btn_row.addWidget(self.run_btn, 1)
        run_lay.addLayout(btn_row)

        self.live_status_lbl = QLabel("Idle • Press F8 anytime to Emergency Stop AI")
        self.live_status_lbl.setObjectName("MutedLabel")
        self.live_status_lbl.setWordWrap(True)
        run_lay.addWidget(self.live_status_lbl)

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
            self.hw_badge.setText(f"🟢 {short_gpu} ({caps.vram_gb}GB)")
            self.hw_badge.setStyleSheet("color: #86EFAC; font-size: 11px; font-weight: 600;")
        elif caps.torch_installed:
            self.hw_badge.setText("CPU PyTorch")
        else:
            self.hw_badge.setText("CPU Imitation (run install_gpu.bat for CUDA)")

        self.ollama_combo.blockSignals(True)
        self.ollama_combo.clear()
        if caps.ollama_vision_models:
            for m in caps.ollama_vision_models:
                self.ollama_combo.addItem(f"{m} (Vision)", m)
        elif caps.ollama_models:
            self.ollama_combo.addItem("No vision model (pull qwen2.5vl / llava)", "")
        else:
            self.ollama_combo.addItem("Ollama not running", "")
        saved = self.store.settings.ai_ollama_model
        if saved:
            i = self.ollama_combo.findData(saved)
            if i >= 0:
                self.ollama_combo.setCurrentIndex(i)
        self.ollama_combo.blockSignals(False)
        self.vlm_btn.setEnabled(bool(caps.ollama_vision_models) and self._selected_demo_stem() is not None)
        self._update_train_btn_label()

    def _update_train_btn_label(self) -> None:
        use_gpu = self.gpu_chk.isChecked() and self._caps.cuda_available
        self.train_btn.setText("⚡ Train on GPU" if use_gpu else "Train Policy (CPU)")

    def _on_ai_settings_changed(self) -> None:
        s = self.store.settings
        s.ai_gpu_enabled = self.gpu_chk.isChecked()
        s.ai_backend = self.backend_combo.currentData() or "auto"
        s.ai_ollama_model = self.ollama_combo.currentData() or ""
        s.ai_capture_fps = int(self.fps_spin.value())
        s.ai_roblox_only = self.roblox_only_chk.isChecked()
        s.ai_action_threshold = round(self.thresh_slider.value() / 100.0, 2)
        s.ai_goal_prompt = self.goal_input.text().strip()
        self.thresh_lbl.setText(f"Action Sensitivity: {self.thresh_slider.value()}%")
        self.store.save()
        self._update_train_btn_label()

    def _selected_demo_stem(self) -> str | None:
        data = self.demo_combo.currentData()
        return str(data) if data else None

    def refresh_demos(self, select_stem: str | None = None) -> None:
        current = select_stem or self._selected_demo_stem()
        self._demos = list_demonstrations()
        self.demo_combo.blockSignals(True)
        self.demo_combo.clear()
        for stem, analysis in self._demos:
            badge = " ✓Trained" if has_trained_model(stem) else ""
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
        self.train_btn.setEnabled(has_demo and not self._training and self._caps.torch_installed)
        self.run_btn.setEnabled(has_demo and not self._training)
        self.del_demo_btn.setEnabled(has_demo and not self.agent.is_running)
        self.vlm_btn.setEnabled(has_demo and bool(self._caps.ollama_vision_models))

        if not stem:
            self.analysis_lbl.setText(
                "Record a 15–60s gameplay clip above so the AI can analyze your key interactions and goal."
            )
            return

        for s, analysis in self._demos:
            if s == stem:
                lines = [analysis.goal_summary]
                if analysis.vlm_analysis:
                    lines.append(f"\nVLM Insight: {analysis.vlm_analysis[:260]}")
                if not self._caps.torch_installed:
                    lines.append("Note: Using fast Visual Imitation (install PyTorch CUDA via install_gpu.bat for GPU neural training).")
                self.analysis_lbl.setText("\n".join(lines))
                break

    def _toggle_watch(self) -> None:
        if self.recorder.is_recording:
            self.recorder.stop()
            self.watch_btn.setText("👁 Watch Me Play")
            self.watch_status_lbl.setText("Analyzing interactions & outcomes...")
            return

        if self.agent.is_running:
            self.agent.stop()

        name = self.demo_name_input.text().strip() or f"{self._current_game_name} Method"
        self.watch_btn.setText("■ Stop Watching")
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
        self.watch_status_lbl.setText(f"● Watching: {frames} frames ({elapsed:.0f}s)")

    def _on_rec_finished(self, stem: str, analysis: DemoAnalysis) -> None:
        self.watch_btn.setText("👁 Watch Me Play")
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

    def _start_training(self) -> None:
        stem = self._selected_demo_stem()
        if not stem or self._training:
            return
        if not self._caps.torch_installed:
            self.live_status_lbl.setText("PyTorch not installed. Run install_gpu.bat for GPU training, or click Run AI Agent for CPU Imitation.")
            return

        self._training = True
        self.train_btn.setEnabled(False)
        self.run_btn.setEnabled(False)
        self.train_bar.setValue(5)
        self.train_bar.show()
        use_gpu = self.gpu_chk.isChecked()
        self.live_status_lbl.setText("Training neural gameplay policy...")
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

    def _run_vlm_analysis(self) -> None:
        stem = self._selected_demo_stem()
        model = self.ollama_combo.currentData()
        if not stem or not model:
            return
        if not self.gpu_chk.isChecked():
            self.live_status_lbl.setText("Enable 'Allow GPU Usage' above to run local Ollama Vision analysis.")
            return
        self.vlm_btn.setEnabled(False)
        self.live_status_lbl.setText(f"Analyzing gameplay keyframes with {model}...")
        goal_hint = self.goal_input.text().strip()

        def _worker() -> None:
            text = analyze_demo_with_ollama_vlm(stem, str(model), goal_hint=goal_hint)
            self._sig_vlm_done.emit(text)

        threading.Thread(target=_worker, name="VLMExplainWorker", daemon=True).start()

    def _on_vlm_done(self, text: str) -> None:
        self.vlm_btn.setEnabled(True)
        self.analysis_lbl.setText(text)
        self.live_status_lbl.setText("VLM gameplay analysis complete.")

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
        self.agent.start(
            file_stem=stem,
            use_gpu=s.ai_gpu_enabled,
            backend=s.ai_backend,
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
            self.run_btn.setText("■ Stop AI Agent")
            self.run_btn.setObjectName("DangerBtn")
            self.watch_btn.setEnabled(False)
            self.train_btn.setEnabled(False)
            self.ai_activity_changed.emit("running")
        else:
            self.run_btn.setText("▶ Run AI Agent")
            self.run_btn.setObjectName("SuccessBtn")
            self.watch_btn.setEnabled(True)
            self.train_btn.setEnabled(self._selected_demo_stem() is not None and self._caps.torch_installed)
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
