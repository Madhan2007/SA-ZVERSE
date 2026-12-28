/**
 * ============================================================================
 * DEVELOPMENT-ONLY MOCK DATA · SA-ZVERSE-EVALUATOR
 * ============================================================================
 * All data in this file is simulated.
 * The rubric is PROPOSED and is NOT an officially approved rubric.
 * Never use this mock data in production.
 * ============================================================================
 */

export const mockEvaluatorProfile = {
  id: "EVAL-DEV-001",
  name: "Dr. Ananya Rao",
  email: "evaluator@sa-zverse.dev",
  role: "Technical Evaluator",
  designation: "Faculty Evaluator · AI Systems",
  organization: "SA-ZVERSE-AI Evaluation Panel",
  initials: "AR",
  accessLevels: ["LEVEL_1", "LEVEL_2"],
  permissions: {
    canFinalizeLevel1: true,
    canAdjustRankings: true,
    canSubmitRankingsToAdmin: true,
    canPublishOfficialResults: false,
  },
};

export const mockEventConfig = {
  eventName: "SA-ZVERSE-AI 2026",
  eventSubtitle: "College AI Agent Challenge",
  currentStage: "LEVEL_1",
  currentStageLabel: "Level 1 · Technical Evaluation",
  level1RequiredFinalizations: 8,

  tieBreakRules: [
    "Higher marks in Tool Integration and Action",
    "Higher marks in Reasoning and Decision-Making",
    "Earlier project submission timestamp",
    "Alphabetical order of Team ID",
  ],

  rubric: {
    status: "PROPOSED",
    approvedMaxMarks: 100,
    notice:
      "Proposed evaluation rubric totaling 100 marks. Final criteria and maximum marks must be confirmed by the official backend.",

    criteria: [
      {
        id: "problem_relevance",
        label: "Problem Relevance",
        maxMarks: 10,
        description:
          "Clarity of the problem statement, real-world need, and alignment with the chosen domain.",
      },
      {
        id: "agent_architecture",
        label: "Agent Architecture and Design",
        maxMarks: 15,
        description:
          "Quality, modularity, and justification of the proposed AI agent architecture.",
      },
      {
        id: "tool_integration",
        label: "Tool Integration and Action",
        maxMarks: 15,
        description:
          "Depth of tool use, function calling, API actions, and error handling in the agent loop.",
      },
      {
        id: "testing_reliability",
        label: "Testing, Reliability and Responsible AI",
        maxMarks: 10,
        description:
          "Evaluation methodology, guardrails, safety, bias mitigation, and failure handling.",
      },
      {
        id: "innovation",
        label: "Innovation and Originality",
        maxMarks: 15,
        description:
          "Novelty of approach, creative use of models and tools, and differentiated value.",
      },
      {
        id: "reasoning_decision",
        label: "Reasoning and Decision-Making",
        maxMarks: 15,
        description:
          "Planning quality, multi-step reasoning, traceability, and adaptive decision-making.",
      },
      {
        id: "working_prototype",
        label: "Working Prototype and Demo",
        maxMarks: 15,
        description:
          "Functional completeness, stability, and quality of the live demonstration.",
      },
      {
        id: "presentation",
        label: "Presentation",
        maxMarks: 5,
        description:
          "Clarity of documentation, architecture visuals, and communication of outcomes.",
      },
    ],
  },
};

const ARCH_IMAGE = "/images/architecture-diagram.jpg";

const project = (data) => ({
  architectureImageUrl: ARCH_IMAGE,

  architectureCaption:
    "Proposed AI agent architecture - simulated project attachment",

  documentation: {
    fileId: "doc-" + data.teamId,
    fileName: data.slug + "-project-documentation.pdf",
    sizeLabel: "2.4 MB",
    authorizedEndpoint:
      "/api/evaluator/files/doc-" + data.teamId + "/content",
  },

  demoVideo: {
    fileId: "vid-" + data.teamId,
    fileName: data.slug + "-demonstration.mp4",
    durationLabel: "04:18",
    authorizedEndpoint:
      "/api/evaluator/files/vid-" + data.teamId + "/stream",
    mockSampleVideoUrl:
      "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4",
  },

  ...data,
});

const teams = [
  {
    id: "SZ26-T014",
    name: "Neural Navigators",
    college: "Vellore Institute of Technology",
    department: "Computer Science & Engineering",
    registrationCode: "REG-2026-0414",
    registeredAt: "2026-02-04T09:12:00Z",
    submissionStatus: "SUBMITTED",
    submittedAt: "2026-03-11T14:22:00Z",
    level1Status: "FINALIZED",
    members: [
      { name: "Aarav Menon", role: "Team Lead · Agent Design" },
      { name: "Diya Krishnan", role: "Backend & Tooling" },
      { name: "Rohan Bhat", role: "Evaluation & Safety" },
    ],
    project: project({
      teamId: "SZ26-T014",
      slug: "neural-navigators",
      title: "AgriSense Agent: Autonomous Crop Advisory & Irrigation Planner",
      domain: "Smart Agriculture",
      problemStatement:
        "Small farmers lack timely localized agronomic guidance combining soil health, weather forecasts, and government schemes.",
      objectives: [
        "Build a multi-agent advisory workflow.",
        "Automate irrigation scheduling using weather APIs.",
        "Provide explainable recommendations.",
      ],
      techStack: [
        "Python",
        "FastAPI",
        "LangGraph",
        "PostgreSQL",
        "pgvector",
        "React",
      ],
      modelsAndTools: [
        "Gemini 1.5 Pro",
        "Sentence Transformers",
        "Open-Meteo API",
        "Soil Health Card API",
        "Custom irrigation calculator",
      ],
      githubUrl: "https://github.com/example-sazverse/agrisense-agent",
    }),
  },

  {
    id: "SZ26-T021",
    name: "Synapse Collective",
    college: "Indian Institute of Technology, Roorkee",
    department: "Electrical & Computer Engineering",
    registrationCode: "REG-2026-0421",
    registeredAt: "2026-02-05T11:40:00Z",
    submissionStatus: "SUBMITTED",
    submittedAt: "2026-03-12T10:05:00Z",
    level1Status: "FINALIZED",
    members: [
      { name: "Ishita Sharma", role: "Team Lead · LLM Systems" },
      { name: "Kabir Malhotra", role: "Retrieval Pipeline" },
      { name: "Meera Iyer", role: "Frontend & UX" },
    ],
    project: project({
      teamId: "SZ26-T021",
      slug: "synapse-collective",
      title: "MedTriage Copilot: Explainable Clinical Intake & Triage Assistant",
      domain: "Healthcare AI",
      problemStatement:
        "Primary health centres face long patient intake queues and inconsistent preliminary triage.",
      objectives: [
        "Assist clinicians with structured symptom intake.",
        "Ground recommendations in approved clinical guidelines.",
        "Maintain human-in-the-loop escalation.",
      ],
      techStack: [
        "Python",
        "LangChain",
        "FastAPI",
        "ChromaDB",
        "Next.js",
        "Docker",
      ],
      modelsAndTools: [
        "Llama 3.1 8B",
        "BioBERT embeddings",
        "ICD-11 lookup tool",
        "Guideline retrieval tool",
        "Red-flag safety classifier",
      ],
      githubUrl: "https://github.com/example-sazverse/medtriage-copilot",
    }),
  },

  {
    id: "SZ26-T027",
    name: "Quantum Quills",
    college: "PSG College of Technology",
    department: "Information Technology",
    registrationCode: "REG-2026-0427",
    registeredAt: "2026-02-06T08:25:00Z",
    submissionStatus: "SUBMITTED",
    submittedAt: "2026-03-12T16:51:00Z",
    level1Status: "FINALIZED",
    members: [
      { name: "Sanjana Raj", role: "Team Lead · Pedagogy" },
      { name: "Vikram Prasad", role: "Agent Engineering" },
      { name: "Nandini Kulkarni", role: "Content & Evaluation" },
    ],
    project: project({
      teamId: "SZ26-T027",
      slug: "quantum-quills",
      title: "Adhyaya: Adaptive Personal Study Agent for Regional-Language Learners",
      domain: "Education Technology",
      problemStatement:
        "Students in regional-language schools struggle to get personalized remedial explanations.",
      objectives: [
        "Generate curriculum-aligned explanations in Tamil and English.",
        "Track misconception patterns.",
        "Provide teacher dashboards.",
      ],
      techStack: [
        "TypeScript",
        "Node.js",
        "Python",
        "Qdrant",
        "React",
        "Supabase",
      ],
      modelsAndTools: [
        "Gemini Flash",
        "IndicTrans2",
        "Curriculum RAG tool",
        "Quiz generator tool",
        "Misconception tracker",
      ],
      githubUrl: "https://github.com/example-sazverse/adhyaya-agent",
    }),
  },

  {
    id: "SZ26-T033",
    name: "Urban Fabric Labs",
    college: "National Institute of Technology, Trichy",
    department: "Civil & Environmental Engineering",
    registrationCode: "REG-2026-0433",
    registeredAt: "2026-02-07T15:05:00Z",
    submissionStatus: "SUBMITTED",
    submittedAt: "2026-03-13T09:34:00Z",
    level1Status: "FINALIZED",
    members: [
      { name: "Harshita Nair", role: "Team Lead · Systems" },
      { name: "Aditya Verma", role: "Data & GIS" },
      { name: "Farah Siddiqui", role: "Visualization" },
    ],
    project: project({
      teamId: "SZ26-T033",
      slug: "urban-fabric-labs",
      title: "CivicPulse: Multi-Agent Municipal Grievance Routing & Urban Heat Monitor",
      domain: "Sustainable Cities",
      problemStatement:
        "Municipal complaints are misrouted and urban heat islands go untracked.",
      objectives: [
        "Classify and route civic complaints.",
        "Correlate satellite temperature with ward infrastructure data.",
        "Generate actionable municipal briefs.",
      ],
      techStack: [
        "Python",
        "FastAPI",
        "CrewAI",
        "PostGIS",
        "React",
        "MapLibre",
      ],
      modelsAndTools: [
        "GPT-4o mini",
        "CLIP",
        "Sentinel-2 data tool",
        "Ward boundary GIS tool",
        "Ticket API connector",
      ],
      githubUrl: "https://github.com/example-sazverse/civicpulse",
    }),
  },

  {
    id: "SZ26-T039",
    name: "LedgerLogic",
    college: "NMIMS University, Mumbai",
    department: "Computer Science & Engineering",
    registrationCode: "REG-2026-0439",
    registeredAt: "2026-02-08T10:18:00Z",
    submissionStatus: "SUBMITTED",
    submittedAt: "2026-03-13T13:48:00Z",
    level1Status: "FINALIZED",
    members: [
      { name: "Pranav Desai", role: "Team Lead · Finance" },
      { name: "Riya Kapoor", role: "ML & Risk" },
      { name: "Devansh Patel", role: "Platform Engineering" },
    ],
    project: project({
      teamId: "SZ26-T039",
      slug: "ledgerlogic",
      title: "ShieldLedger: Agentic Fraud Triage for SME UPI Transactions",
      domain: "FinTech & Security",
      problemStatement:
        "Small businesses lack affordable real-time transaction monitoring.",
      objectives: [
        "Build an explainable anomaly-detection agent.",
        "Automate evidence gathering.",
        "Provide auditable case notes.",
      ],
      techStack: [
        "Python",
        "Kafka",
        "FastAPI",
        "LangGraph",
        "Redis",
        "Angular",
      ],
      modelsAndTools: [
        "Mixtral 8x7B",
        "Isolation Forest",
        "Transaction graph tool",
        "Rule engine",
        "Audit log writer",
      ],
      githubUrl: "https://github.com/example-sazverse/shieldledger",
    }),
  },

  {
    id: "SZ26-T042",
    name: "AccessBridge",
    college: "Sri Venkateswara College of Engineering",
    department: "Computer Science & Engineering",
    registrationCode: "REG-2026-0442",
    registeredAt: "2026-02-09T12:33:00Z",
    submissionStatus: "SUBMITTED",
    submittedAt: "2026-03-14T11:12:00Z",
    level1Status: "FINALIZED",
    members: [
      { name: "Ananya Suresh", role: "Team Lead · Accessibility" },
      { name: "Joel Mathew", role: "Speech & NLP" },
      { name: "Keerthana Balu", role: "Testing & Compliance" },
    ],
    project: project({
      teamId: "SZ26-T042",
      slug: "accessbridge",
      title: "Sahayak: Voice-First Accessibility Agent for Public Service Portals",
      domain: "Accessible AI",
      problemStatement:
        "Visually impaired and low-literacy citizens face barriers when navigating government service portals.",
      objectives: [
        "Enable conversational voice-driven form completion.",
        "Verify eligibility before submission.",
        "Follow WCAG accessibility principles.",
      ],
      techStack: [
        "Python",
        "Whisper",
        "FastAPI",
        "LangGraph",
        "MongoDB",
        "React",
      ],
      modelsAndTools: [
        "Whisper large-v3",
        "Llama 3.1 8B",
        "Portal form-filling tool",
        "Eligibility reasoner",
        "TTS tool",
      ],
      githubUrl: "https://github.com/example-sazverse/sahayak-access",
    }),
  },

  {
    id: "SZ26-T048",
    name: "Verdant Agents",
    college: "Anna University, Chennai",
    department: "Artificial Intelligence & Machine Learning",
    registrationCode: "REG-2026-0448",
    registeredAt: "2026-02-10T09:50:00Z",
    submissionStatus: "SUBMITTED",
    submittedAt: "2026-03-15T15:26:00Z",
    level1Status: "PENDING",
    members: [
      { name: "Karthik Selvan", role: "Team Lead · RL" },
      { name: "Divya Raman", role: "Data Engineering" },
      { name: "Arjun Nair", role: "Simulation" },
    ],
    project: project({
      teamId: "SZ26-T048",
      slug: "verdant-agents",
      title: "GridMind: Multi-Agent Demand Response Coordinator for Campus Microgrids",
      domain: "Sustainable Cities",
      problemStatement:
        "Campus microgrids lack automated coordination of solar, EV charging, and battery storage.",
      objectives: [
        "Coordinate load-shifting agents.",
        "Forecast solar generation and campus demand.",
        "Respect comfort constraints.",
      ],
      techStack: [
        "Python",
        "Ray",
        "FastAPI",
        "TimescaleDB",
        "Grafana",
        "React",
      ],
      modelsAndTools: [
        "Temporal Fusion Transformer",
        "PPO scheduler agent",
        "Modbus energy meter tool",
        "Constraint solver",
        "What-if simulator",
      ],
      githubUrl: "https://github.com/example-sazverse/gridmind",
    }),
  },

  {
    id: "SZ26-T051",
    name: "CipherSprout",
    college: "International Institute of Information Technology, Hyderabad",
    department: "Computer Science",
    registrationCode: "REG-2026-0451",
    registeredAt: "2026-02-11T14:08:00Z",
    submissionStatus: "SUBMITTED",
    submittedAt: "2026-03-16T17:03:00Z",
    level1Status: "PENDING",
    members: [
      { name: "Sneha Reddy", role: "Team Lead · Security" },
      { name: "Rahul Varma", role: "Agent Architecture" },
      { name: "Tanvi Joshi", role: "Red Teaming" },
    ],
    project: project({
      teamId: "SZ26-T051",
      slug: "ciphersprout",
      title: "PromptGuard: Autonomous Red-Team Agent for LLM Application Audits",
      domain: "FinTech & Security",
      problemStatement:
        "Student and startup teams need accessible ways to test LLM application security.",
      objectives: [
        "Automate adversarial test-case generation.",
        "Classify vulnerabilities with evidence traces.",
        "Suggest guardrail configurations and remediations.",
      ],
      techStack: [
        "Python",
        "FastAPI",
        "LangGraph",
        "SQLite",
        "Vite",
        "React",
      ],
      modelsAndTools: [
        "Llama 3.1 70B",
        "Garak probe library",
        "Policy compliance checker",
        "Trace anonymizer",
        "Report generator",
      ],
      githubUrl: "https://github.com/example-sazverse/promptguard",
    }),
  },

  {
    id: "SZ26-T056",
    name: "Helios Dynamics",
    college: "Manipal Institute of Technology",
    department: "Electronics & Communication Engineering",
    registrationCode: "REG-2026-0456",
    registeredAt: "2026-02-12T10:55:00Z",
    submissionStatus: "NOT_SUBMITTED",
    submittedAt: null,
    level1Status: "NOT_SUBMITTED",
    members: [
      { name: "Nikhil Rao", role: "Team Lead" },
      { name: "Shruti Kamat", role: "Embedded Systems" },
    ],
    project: null,
  },

  {
    id: "SZ26-T060",
    name: "BluePeak Innovators",
    college: "Amrita School of Engineering, Bengaluru",
    department: "Computer Science & Engineering",
    registrationCode: "REG-2026-0460",
    registeredAt: "2026-02-13T16:20:00Z",
    submissionStatus: "NOT_SUBMITTED",
    submittedAt: null,
    level1Status: "NOT_SUBMITTED",
    members: [
      { name: "Aswin Thomas", role: "Team Lead" },
      { name: "Lakshmi Priya", role: "Data Science" },
      { name: "Siddharth Rao", role: "Frontend" },
    ],
    project: null,
  },

  {
    id: "SZ26-T064",
    name: "CogniForge",
    college: "Delhi Technological University",
    department: "Software Engineering",
    registrationCode: "REG-2026-0464",
    registeredAt: "2026-02-14T11:02:00Z",
    submissionStatus: "NOT_SUBMITTED",
    submittedAt: null,
    level1Status: "NOT_SUBMITTED",
    members: [
      { name: "Yash Malik", role: "Team Lead" },
      { name: "Simran Gill", role: "Backend" },
    ],
    project: null,
  },
];

/**
 * Simulated Level 1 evaluations.
 * These are development sample marks, NOT official results.
 */
const initialEvaluations = {
  "SZ26-T014": {
    scores: {
      problem_relevance: 9,
      agent_architecture: 9,
      tool_integration: 14,
      testing_reliability: 8,
      innovation: 8,
      reasoning_decision: 13,
      working_prototype: 13,
      presentation: 4,
    },
    comments:
      "Strong tool orchestration and clear agronomic grounding. Recommend adding explicit failure recovery for offline connectivity.",
    status: "FINALIZED",
    evaluatorName: "Dr. Ananya Rao",
    evaluatorId: "EVAL-DEV-001",
    createdAt: "2026-03-17T09:15:00Z",
    updatedAt: "2026-03-17T10:42:00Z",
    finalizedAt: "2026-03-17T10:42:00Z",
    correctionReason: null,
  },

  "SZ26-T021": {
    scores: {
      problem_relevance: 10,
      agent_architecture: 9,
      tool_integration: 13,
      testing_reliability: 10,
      innovation: 8,
      reasoning_decision: 13,
      working_prototype: 12,
      presentation: 5,
    },
    comments:
      "Excellent clinical safety posture and guideline traceability. Human-in-the-loop escalation is well demonstrated.",
    status: "FINALIZED",
    evaluatorName: "Dr. Ananya Rao",
    evaluatorId: "EVAL-DEV-001",
    createdAt: "2026-03-17T11:05:00Z",
    updatedAt: "2026-03-17T12:20:00Z",
    finalizedAt: "2026-03-17T12:20:00Z",
    correctionReason: null,
  },

  "SZ26-T027": {
    scores: {
      problem_relevance: 9,
      agent_architecture: 8,
      tool_integration: 12,
      testing_reliability: 8,
      innovation: 9,
      reasoning_decision: 12,
      working_prototype: 13,
      presentation: 4,
    },
    comments:
      "Thoughtful regional-language adaptation and adaptive difficulty logic.",
    status: "FINALIZED",
    evaluatorName: "Dr. Ananya Rao",
    evaluatorId: "EVAL-DEV-001",
    createdAt: "2026-03-18T09:30:00Z",
    updatedAt: "2026-03-18T10:15:00Z",
    finalizedAt: "2026-03-18T10:15:00Z",
    correctionReason: null,
  },

  "SZ26-T033": {
    scores: {
      problem_relevance: 9,
      agent_architecture: 9,
      tool_integration: 13,
      testing_reliability: 7,
      innovation: 9,
      reasoning_decision: 12,
      working_prototype: 12,
      presentation: 4,
    },
    comments:
      "Compelling GIS integration and civic impact. Testing coverage could be expanded.",
    status: "FINALIZED",
    evaluatorName: "Dr. Ananya Rao",
    evaluatorId: "EVAL-DEV-001",
    createdAt: "2026-03-18T11:40:00Z",
    updatedAt: "2026-03-18T12:55:00Z",
    finalizedAt: "2026-03-18T12:55:00Z",
    correctionReason: null,
  },

  "SZ26-T039": {
    scores: {
      problem_relevance: 8,
      agent_architecture: 9,
      tool_integration: 14,
      testing_reliability: 9,
      innovation: 8,
      reasoning_decision: 12,
      working_prototype: 12,
      presentation: 4,
    },
    comments:
      "Solid investigative traceability and conservative human approval flow.",
    status: "FINALIZED",
    evaluatorName: "Dr. Ananya Rao",
    evaluatorId: "EVAL-DEV-001",
    createdAt: "2026-03-19T09:10:00Z",
    updatedAt: "2026-03-19T10:25:00Z",
    finalizedAt: "2026-03-19T10:25:00Z",
    correctionReason: null,
  },

  "SZ26-T042": {
    scores: {
      problem_relevance: 10,
      agent_architecture: 8,
      tool_integration: 12,
      testing_reliability: 9,
      innovation: 9,
      reasoning_decision: 12,
      working_prototype: 11,
      presentation: 5,
    },
    comments:
      "High social value with thoughtful accessibility testing. Portal integration currently uses a sandboxed mock.",
    status: "FINALIZED",
    evaluatorName: "Dr. Ananya Rao",
    evaluatorId: "EVAL-DEV-001",
    createdAt: "2026-03-19T11:35:00Z",
    updatedAt: "2026-03-19T13:05:00Z",
    finalizedAt: "2026-03-19T13:05:00Z",
    correctionReason: null,
  },
};

const initialNotifications = [
  {
    id: "N-101",
    title: "2 projects awaiting Level 1 evaluation",
    detail:
      "SZ26-T048 and SZ26-T051 have been submitted and are pending review.",
    timestamp: "2026-03-19T13:10:00Z",
    tone: "info",
  },
  {
    id: "N-102",
    title: "Level 2 ranking is currently locked",
    detail:
      "Finalize all required Level 1 evaluations to unlock the ranking workspace.",
    timestamp: "2026-03-19T13:05:00Z",
    tone: "warning",
  },
  {
    id: "N-103",
    title: "Rubric approval pending",
    detail:
      "Proposed criteria currently total 100 marks. Await final backend rubric approval.",
    timestamp: "2026-03-16T08:00:00Z",
    tone: "neutral",
  },
];

const initialRankingAudit = [
  {
    id: "AUD-001",
    action: "PROVISIONAL_RANKING_GENERATED",
    rank: null,
    teamId: null,
    reason:
      "Provisional order computed from finalized Level 1 marks and backend tie-break rules.",
    actor: "System (mock)",
    timestamp: "2026-03-19T13:10:00Z",
  },
];

export const mockInitialState = {
  evaluator: mockEvaluatorProfile,
  event: mockEventConfig,
  teams,
  evaluations: initialEvaluations,
  notifications: initialNotifications,
  rankingAudit: initialRankingAudit,
  manualRankOverrides: {},
  rankingSubmission: null,
  correctionRequests: [],
};