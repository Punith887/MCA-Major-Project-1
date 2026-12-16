# Scope and limitations

**HTTP incident explanations.** Phase 8E recorded `no_evidence`. In `backend/app/services/explanation_service.py` an empty eligible evidence set returns deterministic advisory content before the Gemini request. Incident and audit records can exist without eligible explanation evidence. This result establishes neither provider failure nor a Gemini-generated HTTP diagnosis. Phase 8B separately recorded a grounded Gemini result with three references and two observations. Future work should map sanitized HTTP observations to validated references and test both populated and empty inputs.

**Control boundary.** Approval, simulation and pinned read-only inspection are supported. Actual restart is hard-disabled in the executor. Emergency controls do not enable it. The historical one-shot probe is disabled in the final stack. Automatic repair, checkout fault testing and closed-loop recovery are outside the demonstrated capability.

**Operational limits.** A single VM and local volumes share a failure domain. Disk caps bound storage. They cannot guarantee delivery, retention of every event or recovery. Resource samples do not establish load capacity, availability guarantees or model accuracy. Two historical incidents remain open. Retained records demonstrate continuity for sampled data only.

**Release limits.** The live release depends on VM overlays and external files. Git alone cannot reproduce it. Future release work includes reviewing and versioning sanitized deployment corrections, eliminating the configuration bind override through a tested build, validating a clean-host restore and testing rollback in isolation. Phase 9 did not exercise those procedures, perform a new provider request, rerun regressions or change production configuration.
