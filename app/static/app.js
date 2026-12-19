const API = "/api/v1";

function showError(message) {
  const box = document.querySelector("#session-error") || document.querySelector("#start-error");
  if (!box) return;
  box.textContent = message;
  box.classList.remove("hidden");
}

async function api(path, options = {}) {
  const response = await fetch(API + path, options);
  let data = {};
  try { data = await response.json(); } catch (_) {}
  if (!response.ok) throw new Error(data.detail || "The request could not be completed.");
  return data;
}

function setupLanding() {
  const form = document.querySelector("#start-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = form.querySelector("button");
    submit.disabled = true;
    const formData = new FormData(form);
    try {
      const interview = await api("/interviews", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          candidate_name: formData.get("candidate_name"),
          target_role: formData.get("target_role"),
        }),
      });
      window.location.href = "/interview/" + interview.id;
    } catch (error) {
      showError(error.message);
      submit.disabled = false;
    }
  });

  loadHistory();
}

async function loadHistory() {
  const list = document.querySelector("#history-list");
  if (!list) return;
  try {
    const sessions = await api("/sessions");
    if (!sessions.length) {
      list.textContent = "No interviews yet.";
      return;
    }
    list.innerHTML = "";
    for (const session of sessions) {
      const card = document.createElement("div");
      card.className = "history-card";
      const link = document.createElement("a");
      link.href = "/interview/" + session.id;
      link.innerHTML =
        "<div><strong>" + escapeHtml(session.candidate_name) + "</strong><br><small>" +
        escapeHtml(session.target_role) + "</small></div>" +
        "<small>" + escapeHtml(session.status) + "</small>";
      const remove = document.createElement("button");
      remove.className = "delete-button";
      remove.textContent = "Delete";
      remove.addEventListener("click", async () => {
        if (!window.confirm("Delete this interview and its resume?")) return;
        try {
          await api("/interviews/" + session.id, { method: "DELETE" });
          card.remove();
        } catch (error) {
          showError(error.message);
        }
      });
      card.appendChild(link);
      card.appendChild(remove);
      list.appendChild(card);
    }
  } catch (_) {
    list.textContent = "Interview history is unavailable.";
  }
}

function escapeHtml(value) {
  const element = document.createElement("div");
  element.textContent = value == null ? "" : String(value);
  return element.innerHTML;
}

function setStep(step) {
  document.querySelectorAll(".step-list li").forEach((item) => {
    item.classList.toggle("active", item.dataset.step === step);
  });
}

function showPanel(id) {
  document.querySelectorAll(".flow-panel").forEach((panel) => panel.classList.add("hidden"));
  document.querySelector("#" + id + "-panel").classList.remove("hidden");
  setStep(id === "resume" ? "resume" : id === "profile" ? "profile" : id === "mode" ? "mode" : id === "interview" ? "interview" : "report");
}

function setupInterview() {
  const shell = document.querySelector(".session-shell");
  const interviewId = shell.dataset.interviewId;
  let selectedMode = "text";
  let currentQuestion = null;
  let questionNumber = 1;
  let videoRoom = null;
let micEnabled = true;
let cameraEnabled = true;


  
async function connectVideo() {
  try {
    const status = document.querySelector("#video-status");
    const remoteVideo = document.querySelector("#remote-video");
    const localVideo = document.querySelector("#local-video");
    const videoUI = document.querySelector("#video-interview-ui");

    if (!window.LivekitClient) {
      throw new Error("LiveKit SDK could not load. Refresh the page.");
    }

    status.textContent = "Connecting...";

    const credentials = await api(
      "/interviews/" + interviewId + "/video-token",
      { method: "POST" }
    );

    const { Room, RoomEvent, Track } = window.LivekitClient;

    videoRoom = new Room({
      adaptiveStream: true,
      dynacast: true,
    });

    function displayTrack(track) {
      const element = track.attach();

      if (track.kind === Track.Kind.Video) {
        element.autoplay = true;
        element.playsInline = true;
        element.style.width = "100%";
        element.style.height = "100%";
        element.style.objectFit = "cover";
        remoteVideo.replaceChildren(element);
      }

      if (track.kind === Track.Kind.Audio) {
        element.autoplay = true;
        element.style.display = "none";
        document.body.appendChild(element);
        element.play().catch((error) => {
          console.error("Audio playback blocked:", error);
          status.textContent = "Click the page once to enable audio.";
        });
      }
    }

    videoRoom.on(
      RoomEvent.TrackSubscribed,
      (track, publication, participant) => {
        console.log("Remote track received:", track.kind, participant.identity);
        displayTrack(track);
      }
    );

    videoRoom.on(RoomEvent.TrackUnsubscribed, (track) => {
      track.detach().forEach((element) => element.remove());
    });

    videoRoom.on(RoomEvent.ParticipantConnected, (participant) => {
      console.log("Participant connected:", participant.identity);
    });

    videoRoom.on(RoomEvent.Disconnected, () => {
      status.textContent = "Video disconnected.";
    });

    await videoRoom.connect(
      credentials.server_url,
      credentials.participant_token
    );

    await videoRoom.localParticipant.setMicrophoneEnabled(true);
    await videoRoom.localParticipant.setCameraEnabled(true);

    const cameraPublication =
      videoRoom.localParticipant.getTrackPublication(Track.Source.Camera);

    if (cameraPublication?.track) {
      const element = cameraPublication.track.attach();
      element.autoplay = true;
      element.playsInline = true;
      localVideo.replaceChildren(element);
    }

    // Check tracks that were published before subscription listeners.
    for (const participant of videoRoom.remoteParticipants.values()) {
      console.log("Existing participant:", participant.identity);

      for (const publication of participant.trackPublications.values()) {
        if (publication.track) {
          displayTrack(publication.track);
        }
      }
    }

    videoUI.classList.remove("hidden");
    status.textContent = "Connected. Waiting for avatar tracks.";

  } catch (error) {
    console.error("Video connection error:", error);
    showError("Video connection failed: " + error.message);
    throw error;
  }
}


  document.querySelector("#toggle-mic").addEventListener("click", async () => {
    if (!videoRoom) return;

    micEnabled = !micEnabled;
    await videoRoom.localParticipant.setMicrophoneEnabled(micEnabled);

    document.querySelector("#toggle-mic").textContent =
      micEnabled ? "Mute microphone" : "Unmute microphone";
  });

  document.querySelector("#toggle-camera").addEventListener("click", async () => {
    if (!videoRoom) return;

    cameraEnabled = !cameraEnabled;
    await videoRoom.localParticipant.setCameraEnabled(cameraEnabled);

    document.querySelector("#toggle-camera").textContent =
      cameraEnabled ? "Turn camera off" : "Turn camera on";
  });

  document.querySelector("#disconnect-video").addEventListener("click", async () => {
    if (videoRoom) {
      await videoRoom.disconnect();
      videoRoom = null;
    }

    document.querySelector("#video-interview-ui").classList.add("hidden");
  });


  initialize();

  async function initialize() {
    try {
      const profile = await api("/interviews/" + interviewId + "/profile");
      renderProfile(profile);
      showPanel("profile");
    } catch (_) {
      showPanel("resume");
    }

    const fileInput = document.querySelector("#resume-file");
    const uploadButton = document.querySelector("#upload-button");
    fileInput.addEventListener("change", () => {
      const file = fileInput.files[0];
      if (file) {
        document.querySelector("#upload-label").textContent = file.name;
        uploadButton.disabled = false;
      }
    });

    uploadButton.addEventListener("click", async () => {
      const file = fileInput.files[0];
      if (!file) return;
      uploadButton.disabled = true;
      uploadButton.textContent = "Processing resume...";
      const form = new FormData();
      form.append("file", file);
      try {
        const profile = await api("/interviews/" + interviewId + "/resume", {
          method: "POST",
          body: form,
        });
        renderProfile(profile);
        showPanel("profile");
      } catch (error) {
        showError(error.message);
        uploadButton.disabled = false;
        uploadButton.textContent = "Extract resume";
      }
    });
  }

  function renderProfile(profile) {
    const fields = [
      ["skills", "Skills"],
      ["projects", "Projects"],
      ["education", "Education"],
      ["experience", "Experience"],
      ["certifications", "Certifications"],
      ["tools", "Tools and technologies"],
      ["discussion_topics", "Discussion topics"],
      ["uncertainties", "Uncertainties"],
    ];
    const container = document.querySelector("#profile-fields");
    container.innerHTML = "";
    for (const [key, label] of fields) {
      const field = document.createElement("label");
      field.className = "profile-field";
      field.innerHTML = "<span>" + escapeHtml(label) + "</span>";
      const textarea = document.createElement("textarea");
      textarea.name = key;
      textarea.value = (profile[key] || []).join("\n");
      field.appendChild(textarea);
      container.appendChild(field);
    }
  }

  document.querySelector("#confirm-profile").addEventListener("click", async () => {
    const payload = { confirmed_by_candidate: true };
    document.querySelectorAll("#profile-fields textarea").forEach((textarea) => {
      payload[textarea.name] = textarea.value
        .split("\n")
        .map((item) => item.trim())
        .filter(Boolean);
    });
    try {
      await api("/interviews/" + interviewId + "/profile", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      showPanel("mode");
    } catch (error) {
      showError(error.message);
    }
  });

  document.querySelectorAll(".mode-card").forEach((card) => {
    card.addEventListener("click", () => {
      document.querySelectorAll(".mode-card").forEach((item) => item.classList.remove("selected"));
      card.classList.add("selected");
      selectedMode = card.dataset.mode;
    });
  });

document.querySelector("#start-session").addEventListener("click", async () => {
  const startButton = document.querySelector("#start-session");
  startButton.disabled = true;

  try {
    await api("/interviews/" + interviewId + "/mode", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: selectedMode }),
    });

    const started = await api(
      "/interviews/" + interviewId + "/start",
      { method: "POST" }
    );

    currentQuestion = {
      id: started.question_id,
      question_text: started.current_question
    };

   
showPanel("interview");

if (selectedMode === "video") {
  document.querySelector("#answer-form").classList.add("hidden");
  document.querySelector("#chat-messages").classList.add("hidden");

  await connectVideo();
} else {
  document.querySelector("#answer-form").classList.remove("hidden");
  document.querySelector("#chat-messages").classList.remove("hidden");

  addMessage("ai", currentQuestion.question_text);
}

  } catch (error) {
    showError(error.message);
  } finally {
    startButton.disabled = false;
  }
});

  function addMessage(type, text) {
    const messages = document.querySelector("#chat-messages");
    const message = document.createElement("div");
    message.className = "message " + type;
    message.textContent = text;
    messages.appendChild(message);
    messages.scrollTop = messages.scrollHeight;
  }

  document.querySelector("#answer-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = document.querySelector("#answer-input");
    const submit = event.currentTarget.querySelector("button");
    const answer = input.value.trim();
    if (!answer || !currentQuestion) return;
    submit.disabled = true;
    input.disabled = true;
    addMessage("user", answer);
    try {
      await api("/interviews/" + interviewId + "/answers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question_id: currentQuestion.id, answer_text: answer }),
      });
      input.value = "";
      questionNumber += 1;
      const next = await api("/interviews/" + interviewId + "/next-question", { method: "POST" });
      updateProgress(next.complete ? 8 : questionNumber);
      if (next.complete) {
        addMessage("ai", "You have answered the final question. Prepare to view your report.");
        await finishInterview();
      } else {
        currentQuestion = { id: next.id, question_text: next.question_text };
        addMessage("ai", next.question_text);
      }
    } catch (error) {
      showError(error.message);
    } finally {
      submit.disabled = false;
      input.disabled = false;
      input.focus();
    }
  });

  function updateProgress(number) {
    document.querySelector("#progress-label").textContent = "Question " + Math.min(number, 8) + " of 8";
    document.querySelector("#progress-bar").style.width = (Math.min(number, 8) / 8 * 100) + "%";
  }

  document.querySelector("#end-interview").addEventListener("click", finishInterview);

  async function finishInterview() {
    try {
      await api("/interviews/" + interviewId + "/complete", { method: "POST" });
      const report = await api("/interviews/" + interviewId + "/evaluate", { method: "POST" });
      renderReport(report);
      showPanel("report");
    } catch (error) {
      showError(error.message);
    }
  }

  function renderReport(report) {
    const container = document.querySelector("#report-content");
    const categoryNames = {
      relevance: "Relevance",
      technical_knowledge: "Technical",
      clarity: "Clarity",
      depth: "Depth",
      problem_solving: "Problem solving",
    };
    const categories = Object.entries(report.category_scores).map(([key, value]) =>
      '<article class="category-card"><strong>' + value + '</strong><span>' + escapeHtml(categoryNames[key] || key) + '</span></article>'
    ).join("");
    const strengths = (report.strengths || []).map((item) => "<li>" + escapeHtml(item) + "</li>").join("");
    const improvements = (report.improvements || []).map((item) => "<li>" + escapeHtml(item) + "</li>").join("");
    const topics = (report.recommended_topics || []).map((item) => "<li>" + escapeHtml(item) + "</li>").join("");
    container.innerHTML =
      '<p class="eyebrow">INTERVIEW REPORT</p>' +
      '<div class="report-hero"><div class="score-ring"><strong>' + report.overall_score + '</strong></div>' +
      '<div><h1>' + escapeHtml(report.candidate_name) + '</h1><p>' + escapeHtml(report.target_role) + ' · ' + escapeHtml(report.mode) + ' interview</p><p>' + escapeHtml(report.summary) + '</p></div></div>' +
      '<div class="category-grid">' + categories + '</div>' +
      '<div class="feedback-grid">' +
      '<article class="feedback-card"><h3>Strengths</h3><ul>' + (strengths || "<li>Continue practising to build evidence.</li>") + '</ul></article>' +
      '<article class="feedback-card"><h3>Areas to improve</h3><ul>' + (improvements || "<li>Add concrete examples and explain trade-offs.</li>") + '</ul></article>' +
      '</div><article class="feedback-card" style="margin-top:14px"><h3>Recommended topics</h3><ul>' + topics + '</ul></article>' +
      '<p class="alert">' + escapeHtml(report.disclaimer) + '</p>' +
      '<a class="primary-button" href="/" style="display:inline-block;text-decoration:none;margin-top:12px">Start another interview</a>';
  }
}
