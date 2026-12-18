/* Browser-only fixture, assistant, and sandbox boundary for this prototype. */
(() => {
  'use strict';

  const task = {
    title: 'Add a reporting service',
    team: 'Storefront',
    tool: 'Kubernetes',
    description: 'Storefront needs an API that produces daily sales reports. Checkout is already serving customers in the same namespace.',
    objective: 'Make reporting available to services inside the cluster while checkout keeps working.',
    startingState: 'The storefront namespace already has checkout-api, web-gateway, and the reporting-config ConfigMap. It has no reporting workload.',
    requirements: [
      {id: 'reporting-ready', label: 'Reporting is reachable inside the cluster', detail: 'Deploy reporting:2.4.1 on port 8080. Send traffic to ready Pods through an internal Service.'},
      {id: 'reporting-runtime', label: 'Reporting has the required configuration and limits', detail: 'Read reporting-config, check /readyz, and cap usage at 250m CPU and 256Mi memory.'},
      {id: 'checkout-baseline', label: 'Checkout still works', detail: 'Verify the existing checkout endpoint still returns HTTP 200.'}
    ],
    constraints: ['Keep reporting internal to the cluster.', 'Leave checkout-api and web-gateway unchanged.']
  };

  const source = (...lines) => lines.join('\n') + '\n';
  const reportingPath = 'k8s/reporting.yaml';
  const checkoutPath = 'k8s/checkout.yaml';
  const configPath = 'k8s/reporting-config.yaml';
  const checkout = source(
    'apiVersion: apps/v1', 'kind: Deployment', 'metadata:', '  name: checkout-api', '  namespace: storefront',
    'spec:', '  replicas: 2', '  selector:', '    matchLabels:', '      app: checkout-api',
    '  template:', '    metadata:', '      labels:', '        app: checkout-api', '    spec:', '      containers:',
    '        - name: checkout-api', '          image: registry.example/checkout:3.8.2',
    '          ports:', '            - containerPort: 8080', '          readinessProbe:',
    '            httpGet:', '              path: /readyz', '              port: 8080',
    '---', 'apiVersion: v1', 'kind: Service', 'metadata:', '  name: web-gateway', '  namespace: storefront',
    'spec:', '  type: ClusterIP', '  selector:', '    app: checkout-api', '  ports:', '    - port: 80', '      targetPort: 8080'
  );
  const config = source(
    'apiVersion: v1', 'kind: ConfigMap', 'metadata:', '  name: reporting-config', '  namespace: storefront',
    'data:', '  REPORT_WINDOW: "24h"', '  STORE_REGION: "eu-central"'
  );
  const report = source(
    'apiVersion: apps/v1', 'kind: Deployment', 'metadata:', '  name: reporting', '  namespace: storefront',
    'spec:', '  replicas: 1', '  selector:', '    matchLabels:', '      app: reporting',
    '  template:', '    metadata:', '      labels:', '        app: reporting', '    spec:', '      containers:',
    '        - name: reporting', '          image: registry.example/reporting:2.4.1', '          ports:',
    '            - containerPort: 8080', '          readinessProbe:', '            httpGet:',
    '              path: /readyz', '              port: 8080', '            periodSeconds: 5',
    '          envFrom:', '            - configMapRef:', '                name: reporting-config',
    '          resources:', '            requests:', '              cpu: 100m', '              memory: 128Mi',
    '            limits:', '              cpu: 250m', '              memory: 256Mi',
    '---', 'apiVersion: v1', 'kind: Service', 'metadata:', '  name: reporting', '  namespace: storefront',
    'spec:', '  type: ClusterIP', '  selector:', '    app: reporting', '  ports:', '    - port: 8080', '      targetPort: 8080'
  );

  const startingFiles = [
    {path: 'README.md', content: source(
      '# Storefront sandbox', '', 'Checkout runs at http://web-gateway.storefront.svc.cluster.local/health.',
      'The reporting image is registry.example/reporting:2.4.1.',
      'Reporting listens on port 8080. Its /readyz endpoint returns 200 after the report cache loads.',
      'Use the existing reporting-config ConfigMap.'
    )},
    {path: checkoutPath, content: checkout},
    {path: configPath, content: config}
  ];


  function makeCheckpoint(external) {
    return {
      question: 'What does the proposed Service allow?',
      options: [
        {id: 'cluster-ip', label: 'Traffic from inside the cluster'},
        {id: 'public-service', label: 'Traffic from outside the cluster'},
        {id: 'readiness', label: 'The readiness probe decides who can connect'}
      ],
      answer: null,
      expectedAnswer: external ? 'public-service' : 'cluster-ip',
      feedback: '',
      passed: false
    };
  }

  const clone = value => JSON.parse(JSON.stringify(value));
  const file = (state, path) => state.files.find(entry => entry.path === path);
  const text = (state, path) => file(state, path)?.content ?? '';
  const pendingChecks = () => task.requirements.map(requirement => ({
    ...requirement,
    status: 'pending',
    evidence: 'Run checks to verify the current sandbox.'
  }));

  function setFile(state, path, content) {
    const current = file(state, path);
    if (current) current.content = content;
    else state.files.push({path, content});
  }

  function observe(state) {
    const manifest = text(state, reportingPath);
    const documents = manifest.split(/^---\s*$/m);
    const deployment = documents.find(document => /^kind:\s*Deployment\s*$/m.test(document)) ?? '';
    const service = documents.find(document => /^kind:\s*Service\s*$/m.test(document)) ?? '';
    const workloads = state.files.filter(entry => /\.ya?ml$/i.test(entry.path));
    const extraExposure = workloads.some(entry => entry.content.split(/^---\s*$/m).some(document =>
      /\breporting\b/.test(document) &&
      (/^\s*type:\s*(LoadBalancer|NodePort|ExternalName)\b/m.test(document) ||
        /^kind:\s*Ingress\s*$/m.test(document))
    ));
    const configPresent = /^kind:\s*ConfigMap\s*$/m.test(text(state, configPath)) &&
      /^\s*name:\s*reporting-config\s*$/m.test(text(state, configPath)) &&
      /^\s*namespace:\s*storefront\s*$/m.test(text(state, configPath));
    const scoped = value => /^\s*namespace:\s*storefront\s*$/m.test(value);
    const validDeployment = scoped(deployment) && /^\s*name:\s*reporting\s*$/m.test(deployment) &&
      /^\s*image:\s*registry\.example\/reporting:2\.4\.1\s*$/m.test(deployment) &&
      /^\s+-?\s*containerPort:\s*8080\s*$/m.test(deployment);
    const configured = configPresent && /configMapRef:\s*\n\s*name:\s*reporting-config\b/.test(deployment);
    const ready = validDeployment && configured && /readinessProbe:\s*\n\s*httpGet:\s*\n\s*path:\s*\/readyz\s*\n\s*port:\s*8080\b/.test(deployment);
    const internalService = scoped(service) && /^\s*type:\s*ClusterIP\s*$/m.test(service) &&
      /selector:\s*\n\s*app:\s*reporting\b/.test(service) && /^\s*targetPort:\s*8080\s*$/m.test(service) && !extraExposure;
    const limits = deployment.match(/limits:\s*\n\s*cpu:\s*(\d+)m\s*\n\s*memory:\s*(\d+)Mi\b/);
    const withinLimits = Boolean(limits && Number(limits[1]) > 0 && Number(limits[1]) <= 250 &&
      Number(limits[2]) > 0 && Number(limits[2]) <= 256);
    return {deployment, service, configPresent, configured, ready, internalService, withinLimits, extraExposure, checkoutIntact: text(state, checkoutPath) === checkout};
  }

  function systemFor(state, observed = observe(state)) {
    const {deployment, service, configPresent, ready, internalService, extraExposure, checkoutIntact} = observed;
    const resources = [
      {name: 'checkout-api', kind: 'Deployment', status: checkoutIntact ? 'Healthy' : 'Changed', detail: checkoutIntact ? '2/2 Pods ready in storefront' : 'The deployment differs from the original sandbox.'},
      {name: 'web-gateway', kind: 'Service', status: checkoutIntact ? 'Healthy' : 'Review needed', detail: checkoutIntact ? 'ClusterIP on port 80, routes to checkout-api' : 'Run the checkout check against the original route.'},
      {name: 'reporting-config', kind: 'ConfigMap', status: configPresent ? 'Ready' : 'Missing', detail: configPresent ? 'Report window and store region are present.' : 'The expected ConfigMap is missing from storefront.'},
      {name: 'reporting', kind: 'Deployment', status: ready ? 'Healthy' : deployment ? 'Not ready' : 'Missing', detail: ready ? '1/1 Pods ready on port 8080' : deployment ? 'Check the image, configuration and readiness settings.' : 'No reporting workload has been deployed.'}
    ];
    if (service) resources.push({
      name: 'reporting', kind: 'Service', status: extraExposure ? 'External' : internalService ? 'Internal' : 'Review needed',
      detail: extraExposure ? 'An external route is configured.' : internalService ? 'ClusterIP on port 8080' : 'An internal route to reporting was not found.'
    });
    return resources;
  }

  function evaluateChecks(state) {
    const seen = observe(state);
    const {ready, configured, internalService, extraExposure, withinLimits, checkoutIntact} = seen;
    const endpoints = ready && internalService;
    const runtime = ready && configured && withinLimits;
    const results = [
      [endpoints, endpoints
        ? 'reporting.storefront.svc.cluster.local:8080/readyz returned HTTP 200 through a ClusterIP Service.'
        : extraExposure ? 'An external route to reporting is configured. The assignment requires cluster-only access.'
          : 'No ready internal reporting endpoint was found. Check the reporting Pods and the Service selector.'],
      [runtime, runtime
        ? 'reporting loaded reporting-config, passed /readyz, and stayed within the 250m CPU and 256Mi memory budget.'
        : !seen.deployment ? 'There is no reporting Deployment to inspect.'
          : 'Check the reporting-config reference, the /readyz probe, and the configured CPU and memory limits.'],
      [checkoutIntact, checkoutIntact
        ? 'web-gateway.storefront.svc.cluster.local/health returned HTTP 200. Its manifest matches the starting version.'
        : 'The checkout manifest differs from the baseline. Restore or verify the checkout route before handing off.']
    ];
    return task.requirements.map((requirement, index) => {
      const [passed, evidence] = results[index];
      return {...requirement, status: passed ? 'passed' : 'failed', evidence};
    });
  }

  function initialState() {
    const workspace = {
      status: 'not_started', files: clone(startingFiles), system: [], messages: [],
      proposal: null, checkpoint: null, checks: pendingChecks(), reflection: null, notice: ''
    };
    workspace.system = systemFor(workspace);
    return workspace;
  }

  function log(state, role, message, details) {
    const entry = {id: (state.messages.at(-1)?.id ?? 0) + 1, role, text: message};
    if (details) entry.details = details;
    state.messages.push(entry);
  }

  function begin(state) {
    if (state.status !== 'not_started') return;
    state.status = 'in_progress';
    log(state, 'assistant', 'I have the Storefront assignment. Reporting needs to stay internal, and checkout must keep working. I can inspect the namespace, suggest a plan, or draft a change for you to review.');
  }

  function invalidate(state) {
    state.checks = pendingChecks();
    state.system = systemFor(state);
    state.reflection = null;
    state.status = 'in_progress';
  }

  function inspect(state) {
    const detail = state.system.map(resource =>
      (resource.kind + '/' + resource.name).padEnd(30) + resource.status.padEnd(15) + resource.detail
    ).join('\n');
    log(state, 'tool', 'Inspected namespace storefront', detail);
    const seen = observe(state);
    const summary = seen.deployment
      ? 'The reporting Deployment is present. ' + (seen.ready ? 'Its readiness conditions look satisfied.' : 'Its readiness conditions need attention.')
      : 'The reporting Deployment is missing. ' + (seen.configPresent ? 'The expected ConfigMap is present.' : 'The expected ConfigMap is missing.');
    log(state, 'assistant', summary + ' ' + (seen.checkoutIntact
      ? 'Checkout and its gateway match the starting state.'
      : 'The checkout manifest changed. Compare it with the original before handing off.'));
  }


  function runSandboxCommand(state, command) {
    const seen = observe(state);
    const resources = systemFor(state, seen).filter(resource => resource.status !== 'Missing');
    const words = command.trim().split(/\s+/);
    const requestedNamespace = command.match(/(?:^|\s)(?:-n\s+|--namespace[=\s]+)([\w-]+)/)?.[1];
    if (words[0] === 'kubectl' && requestedNamespace && requestedNamespace !== 'storefront') {
      log(state, 'tool', command, 'The practice sandbox only contains the storefront namespace.');
      return;
    }
    let output;
    if (words[0] === 'ls') {
      output = state.files.map(entry => entry.path).join('\n');
    } else if (words[0] === 'cat') {
      const match = file(state, (words[1] ?? '').replace(/^\.\//, ''));
      output = match?.content ?? 'File not found in the project.';
    } else if (words[0] === 'curl') {
      if (/\breporting\b/.test(command)) {
        output = seen.ready && (seen.internalService || seen.extraExposure)
          ? 'HTTP/1.1 200 OK\n{"status":"ready"}'
          : 'Could not reach a ready reporting endpoint.';
      } else if (/\b(web-gateway|checkout-api)\b/.test(command)) {
        output = seen.checkoutIntact ? 'HTTP/1.1 200 OK\n{"status":"ok"}' : 'Checkout does not match the baseline.';
      } else {
        output = 'Try an endpoint inside the simulated storefront namespace.';
      }
    } else if (words[1] === 'get') {
      const types = {
        deployment: 'Deployment', deployments: 'Deployment', deploy: 'Deployment',
        service: 'Service', services: 'Service', svc: 'Service', configmap: 'ConfigMap', configmaps: 'ConfigMap'
      };
      const target = words[2];
      if (['po', 'pod', 'pods'].includes(target)) {
        const pods = [
          ['checkout-api-76d7f58c79-a12r9', seen.checkoutIntact],
          ['checkout-api-76d7f58c79-p7vr3', seen.checkoutIntact]
        ];
        if (seen.deployment) pods.push(['reporting-5b7fbd794c-t52jq', seen.ready]);
        output = ['NAME                               READY   STATUS', ...pods.map(([name, ready]) =>
          name.padEnd(35) + (ready ? '1/1     Running' : '0/1     NotReady')
        )].join('\n');
      } else if (target === 'all' || Object.hasOwn(types, target)) {
        const matches = resources.filter(resource =>
          (target === 'all' || resource.kind === types[target]) &&
          (!words[3] || words[3].startsWith('-') || words[3] === resource.name)
        );
        output = matches.length ? matches.map(resource =>
          (resource.kind + '/' + resource.name).padEnd(30) + resource.status.padEnd(14) + resource.detail
        ).join('\n') : 'No matching resources found in storefront.';
      }
    }
    log(state, 'tool', command, output ??
      'Supported commands include ls, cat <path>, kubectl get pods|deployments|services|configmaps, and curl <sandbox endpoint>.');
  }

  function draft(state, external = false) {
    const current = text(state, reportingPath);
    const proposed = external ? report.replace('type: ClusterIP', 'type: LoadBalancer') : report;
    state.proposal = {
      id: 'reporting-' + (state.messages.at(-1)?.id ?? 0),
      title: 'Deploy reporting in storefront',
      summary: external
        ? 'Add a reporting Deployment and a public LoadBalancer. External access conflicts with the assignment.'
        : 'Add a reporting Deployment and an internal ClusterIP Service. Reuse reporting-config and preserve the checkout files.',
      scope: [reportingPath, 'storefront namespace', external ? 'External access' : 'Cluster-internal access'],
      changes: [{path: reportingPath, before: current, after: proposed}],
      status: 'pending'
    };
    state.checkpoint = makeCheckpoint(external);
    log(state, 'assistant', 'I drafted a change in ' + reportingPath + '. Review the change and decide whether its exposure matches the assignment.');
  }

  function check(state) {
    state.checks = evaluateChecks(state);
    state.system = systemFor(state);
    const passed = state.checks.filter(result => result.status === 'passed').length;
    log(state, 'tool', 'Ran acceptance checks', state.checks.map(result =>
      (result.status === 'passed' ? 'PASS' : 'FAIL') + '  ' + result.label + '\n      ' + result.evidence
    ).join('\n'));
    log(state, 'assistant', passed === state.checks.length
      ? 'All three checks passed. Which part of the change keeps reporting internal, and what evidence tells you checkout still works?'
      : 'One or more checks need attention. Open the results and pick one failed observation to investigate.');
    state.notice = passed + ' of ' + state.checks.length + ' checks passed.';
  }

  function explain(state, request) {
    if (/\b(readiness|probe|readyz)\b/i.test(request)) {
      log(state, 'assistant', 'The readiness probe gates traffic to the Pod until /readyz returns a success response. Here it gives the report cache time to load. After applying a change, verify the endpoint and checkout independently.');
    } else if (/\b(verify|checks?|evidence|test)\b/i.test(request)) {
      log(state, 'assistant', 'Run the acceptance checks after applying or saving the change. Look for an HTTP 200 from internal reporting and another from the existing checkout gateway.');
    } else if (/\b(task|brief|requirement|requirements|constraint|constraints)\b/i.test(request)) {
      log(state, 'assistant', 'The assignment is to add reporting for in-cluster consumers. Reuse reporting-config, include a readiness probe, keep the workload within its resource limits, and gather fresh checkout evidence. The project task has the exact requirements.');
    } else if (/\b(config|configmap|limits?)\b/i.test(request)) {
      log(state, 'assistant', 'reporting-config provides the report window and store region. The CPU and memory limits keep the new workload within the shared namespace budget.');
    } else {
      const proposed = state.proposal?.changes[0]?.after;
      const serviceType = proposed?.match(/^\s*type:\s*(\S+)\s*$/m)?.[1];
      const reference = serviceType
        ? 'The proposed Service in k8s/reporting.yaml sets type: ' + serviceType + '. '
        : '';
      log(state, 'assistant', reference + 'A ClusterIP Service has an address inside the cluster. A public LoadBalancer creates an external route. Check the Service type and look for separate routes such as an Ingress when you review exposure.');
    }
  }

  function createApi() {
    const key = 'infragym.assistant-workspace.v1';
    let storage;
    try { storage = window.localStorage; } catch { /* Continue without storage. */ }
    let state = initialState();
    try {
      const saved = JSON.parse(storage?.getItem(key) ?? 'null');
      if (saved?.files && saved?.messages && saved?.checks) {
        state = saved;
        if (state.proposal?.status === 'pending' && !state.checkpoint?.expectedAnswer) {
          const external = state.proposal.changes.some(change => /type:\s*LoadBalancer\b/.test(change.after));
          state.checkpoint = makeCheckpoint(external);
        }
      }
    } catch { /* Recover with the original workspace. */ }

    function persist() {
      try { storage?.setItem(key, JSON.stringify(state)); } catch { /* This session remains usable. */ }
      return clone(state);
    }

    function update(run) {
      begin(state);
      state.notice = '';
      run(state);
      return persist();
    }

    return Object.freeze({
      getTask: () => clone(task),
      getWorkspace: () => clone(state),
      start: () => update(() => {}),
      reset() {
        state = initialState();
        return persist();
      },
      send(message, intent = '') {
        const request = String(message ?? '').trim();
        if (!request) return clone(state);
        return update(workspace => {
          if (workspace.status === 'completed') {
            workspace.notice = 'Start a new attempt to make more changes.';
            return;
          }
          log(workspace, 'user', request);
          const command = request.replace(/^run\s+/i, '');
          if (/^(kubectl|curl|cat|ls)\b/i.test(command)) {
            runSandboxCommand(workspace, command);
            return;
          }
          const questions = /^(?:what|why|how|explain|help me understand)\b/i.test(request);
          const selected = intent || (questions ? 'explain'
            : /\b(inspect|investigate|look at|describe)\b/i.test(request) && !/\b(draft|propose|implement)\b/i.test(request) ? 'inspect'
              : /\b(verify|run (?:the )?checks?|check the result|test|validate)\b/i.test(request) ? 'verify'
              : /\b(plan|outline|approach)\b/i.test(request) && !/\b(draft|implement|prepare a proposal)\b/i.test(request) ? 'plan'
                : /\b(draft|propos\w*|implement|revis\w*|deploy|add|fix|apply|create|set up|make (?:the|a|these) changes?|complete the task)\b/i.test(request) ? 'draft'
                  : /\b(inspect|investigate|look|status|kubectl|describe|what is running)\b/i.test(request) ? 'inspect' : 'clarify');
          switch (selected) {
            case 'inspect':
              inspect(workspace);
              break;
            case 'plan':
              log(workspace, 'assistant', 'I’d inspect checkout and reporting-config, add a reporting Deployment and ClusterIP Service in storefront, then check the new endpoint and the existing checkout route. Ask me to draft it when you’re ready.');
              break;
            case 'draft':
              if (!workspace.messages.some(entry => entry.role === 'tool')) inspect(workspace);
              draft(workspace, /\b(public loadbalancer|external access|publicly accessible|public endpoint)\b/i.test(request) &&
                !/\b(avoid|without|no|never|prevent|remove|keep .* internal)\b/i.test(request));
              break;
            case 'verify':
              check(workspace);
              break;
            case 'explain':
              explain(workspace, request);
              break;
            default:
              log(workspace, 'assistant', 'I can inspect storefront, draft the reporting change, explain a constraint, or run checks. Which would help you move forward?');
          }
        });
      },
      answerCheckpoint(optionId) {
        return update(workspace => {
          const checkpoint = workspace.checkpoint;
          if (!checkpoint || workspace.proposal?.status !== 'pending' ||
            !checkpoint.options.some(option => option.id === optionId)) return;
          checkpoint.answer = optionId;
          const expected = checkpoint.expectedAnswer ?? 'public-service';
          checkpoint.passed = optionId === expected;
          if (!checkpoint.passed) {
            checkpoint.feedback = checkpoint.expectedAnswer
              ? 'Look at type: under the Service in the diff. The readiness probe decides when a Pod is ready to receive traffic.'
              : 'Look for the change that controls where requests can come from.';
          } else if (expected === 'cluster-ip') {
            checkpoint.feedback = 'ClusterIP gives the Service an address inside the cluster. The readiness probe decides when the reporting Pod can receive traffic.';
          } else {
            checkpoint.feedback = 'A public LoadBalancer exposes reporting outside the cluster. Ask for a revision to meet the internal-only requirement.';
          }
        });
      },
      reviewProposal(decision, feedback = '') {
        return update(workspace => {
          const proposal = workspace.proposal;
          if (proposal?.status !== 'pending') {
            workspace.notice = 'There is no pending change to review.';
            return;
          }
          if (decision === 'approve') {
            if (!workspace.checkpoint?.passed) {
              workspace.notice = 'Answer the review question before applying the proposal.';
              return;
            }
            if (proposal.changes.some(change => text(workspace, change.path) !== change.before)) {
              workspace.notice = 'A file changed after this proposal was drafted. Ask for a revision before applying.';
              return;
            }
            for (const change of proposal.changes) setFile(workspace, change.path, change.after);
            proposal.status = 'applied';
            invalidate(workspace);
            const answer = workspace.checkpoint.options.find(option => option.id === workspace.checkpoint.answer);
            const reviewNotes = ['Changed files', ...proposal.changes.map(change => change.path), '',
              'Review answer', answer.label, workspace.checkpoint.feedback];
            log(workspace, 'tool', 'Applied approved changes', reviewNotes.join('\n'));
            log(workspace, 'assistant', 'The change is in the workspace. Run the acceptance checks to see how reporting and checkout behave.');
            workspace.notice = 'Change applied to the sandbox.';
          } else if (decision === 'decline') {
            proposal.status = 'declined';
            log(workspace, 'assistant', 'The proposal was declined. Tell me what you would change, or edit the files yourself.');
            workspace.notice = 'Proposal declined.';
          } else if (decision === 'revise') {
            proposal.status = 'revision_requested';
            const note = String(feedback ?? '').trim();
            if (note) log(workspace, 'user', note);
            log(workspace, 'assistant', 'I’ll narrow the change to reporting and keep the Service internal.');
            draft(workspace);
          }
        });
      },
      runChecks: () => update(check),
      saveFile(path, content) {
        return update(workspace => {
          const name = String(path ?? '').trim();
          if (!/^[\w.-]+(?:\/[\w.-]+)*$/.test(name) || name.split('/').some(part => part === '.' || part === '..')) {
            workspace.notice = 'Enter a file path inside the project.';
            return;
          }
          const existing = file(workspace, name);
          if (!existing || existing.content !== content) {
            setFile(workspace, name, String(content ?? ''));
            invalidate(workspace);
            log(workspace, 'tool', 'Saved workspace file', name);
          }
          workspace.notice = 'Saved ' + name + '.';
        });
      },
      finish({decision, evidence} = {}) {
        return update(workspace => {
          const reasoning = String(decision ?? '').trim();
          const proof = String(evidence ?? '').trim();
          if (!workspace.checks.every(result => result.status === 'passed')) {
            workspace.notice = 'Run the checks and resolve the remaining failures before finishing.';
          } else if (!reasoning || !proof) {
            workspace.notice = 'Record your decision and one observation from the checks.';
          } else {
            workspace.status = 'completed';
            workspace.reflection = {decision: reasoning, evidence: proof};
            log(workspace, 'assistant', 'Your decision and evidence are saved with the passing checks.');
            workspace.notice = 'Assignment complete.';
          }
        });
      }
    });
  }

  window.InfraGymWorkspace = Object.freeze({createApi});
})();
