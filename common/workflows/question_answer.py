"""Independent Q&A jobs; questions, answers and transcripts stay in Postgres."""

from datetime import timedelta

from temporalio import workflow
from temporalio.exceptions import ActivityError

from common.workflows.transcription import DB_RETRY, LLM_RETRY, LLM_TASK_QUEUE, TASK_QUEUE


def workflow_id(question_id: str) -> str:
    return f"question-answer-{question_id}"


@workflow.defn
class QuestionAnswerWorkflow:
    @workflow.run
    async def run(self, question_id: str) -> None:
        try:
            await workflow.execute_activity(
                "generate_question_answer",
                question_id,
                task_queue=LLM_TASK_QUEUE,
                start_to_close_timeout=timedelta(minutes=10),
                retry_policy=LLM_RETRY,
            )
        except ActivityError:
            await workflow.execute_activity(
                "fail_question_answer",
                question_id,
                task_queue=TASK_QUEUE,
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=DB_RETRY,
            )
            raise
