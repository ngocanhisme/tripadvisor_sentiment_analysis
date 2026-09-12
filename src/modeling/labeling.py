import io
import json
import os
import sys
import time
from pathlib import Path

import pandas as pd
from google import genai
from google.genai import types
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.modeling.load_data import load_data
from src.common.storage import ensure_bucket, get_minio_client, upload_bytes
from src.common.project_paths import load_project_env

load_project_env()


# 1. Define the updated Pydantic schemas for batch outputs
class SingleReviewPrediction(BaseModel):
    index: int  # Matches the DataFrame index to guarantee safe alignment
    aspect: str  # e.g., "1,2,3,4"
    sentiment: str  # e.g., "2,0,1,2"
    confidence: str  # e.g., "0.9, 0.8, 0.95"


class BatchResponseSchema(BaseModel):
    predictions: list[SingleReviewPrediction]


# 2. Initialize the Gemini Client
client = genai.Client()  # Automatically picks up GEMINI_API_KEY from environment


def call_model_with_retry(prompt, system_instruction, response_schema, max_retries=5):
    # Base delay increased to 10s to give the 250k TPM / 5 RPM limit room to breathe
    delay = 10
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model="gemini-3.1-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=response_schema,
                    temperature=0.1,
                ),
            )
            return response

        except Exception as e:
            msg = str(e).lower()
            # Catch both server-busy errors (503) and rate-limiting/quota errors (429)
            is_retryable = any(
                k in msg
                for k in [
                    "503",
                    "unavailable",
                    "high demand",
                    "429",
                    "quota",
                    "rate limit",
                ]
            )

            if is_retryable:
                if attempt < max_retries - 1:
                    print(
                        f"Rate limit or API busy (attempt {attempt+1}/{max_retries}). Retrying in {delay}s..."
                    )
                    time.sleep(delay)
                    delay *= 2
                    continue
                else:
                    print("Max retries reached for model generation.")
            raise


def label_dataset(labeled_csv, unlabeled_df):
    print("Loading datasets...")
    samples_df = pd.read_csv(labeled_csv)
    unlabeled_df = unlabeled_df.fillna("")

    # Pre-allocate column headers to prevent pandas fragmentation alerts
    unlabeled_df["aspect"] = "PENDING"
    unlabeled_df["sentiment"] = "PENDING"
    unlabeled_df["confidence"] = "PENDING"

    # 3. Build the Few-Shot Context from your 100 samples
    few_shot_examples = "Here are some correctly labeled examples to learn from:\n\n"
    for _, row in samples_df.iterrows():
        few_shot_examples += (
            f"Title: {row.get('review_title', 'No Title')}\n"
            f"Comment: {row.get('review_comment', '')}\n"
            f"Description: {row.get('description', '')}\n"
            f"Breadcrumb: {row.get('breadcrumb', '')}\n"
            f"Rating: {row.get('rating', '')}\n"
            f"-> aspect: '{row.get('aspect', '')}', sentiment: '{row.get('sentiment', '')}'\n\n"
        )

    # 4. Construct the System Instruction
    system_instruction = f"""
        You are an expert data labeler for tourism reviews. 
        Analyze the provided review_title (if available), review_comment (primary source), tourist spot description (useful for context), breadcrumb, and rating.

        ASPECT CATEGORIES & DEFINITIONS:
        0: no_label 
        - Use when the review is completely irrelevant, spam, ambiguous, or lacks any coherent meaning.
        1: attractions_and_sightseeing 
        - The primary physical draws of the destination. 
        - Sub-aspects: Natural/Scenic (views, forests, mountains, beaches, wildlife, caves, parks) and Cultural/Historical (museums, exhibits, temples, tombs, history, buildings, architecture).
        2: activities_and_recreation 
        - What tourists actively do at the destination.
        - Sub-aspects: Guided tours, boat rides, hiking, walking, swimming (pools), shopping (markets), nightlife, and entertainment.
        3: logistics_and_infrastructure 
        - Practicalities of moving around, staying, and digital access.
        - Sub-aspects: Transportation, travel time, physical accessibility, built environment (hotels, streets, bridges), booking processes, and Wi-Fi/technology.
        4: climate_and_atmosphere 
        - The intangible feel and environmental conditions.
        - Sub-aspects: Weather, nights, temperature, overall vibe, ambiance, and the "feel" of the overall experience.
        5: visitor_comfort_and_operation 
        - Operational friction points and sharing spaces with others.
        - Sub-aspects: Crowd sizes, long queues, safety, security, and overt tourism.
        6: service_and_value 
        - The transactional and interpersonal relationship with providers/locals.
        - Sub-aspects: Customer service, friendliness of staff/locals, pricing, hidden costs, scams, and overall value for money.
        7: dining_and_culinary 
        - Everything related to eating and drinking.
        - Sub-aspects: Food quality, drink selection, restaurants, cafes, and local cuisine.
        8: cleanliness_and_hygiene 
        - Sanitary conditions of the environment or facilities.
        - Sub-aspects: Trash, room/facility cleanliness, hygiene standards, and food safety.
        9: general_overall 
        - Use when the review is broad, touches on everything generally, or simply says "Great place!" without specifying any particular aspect.

        SENTIMENT CATEGORIES:
        0: negative
        1: neutral
        2: positive

        RULES:
        - You will be given a BATCH of multiple reviews to label at once.
        - Provide a corresponding array prediction item for every single item in the batch.
        - Match the given 'Index' completely accurately in your structured output object.
        - One review can have multiple aspects. 
        - The sentiment output must correspond exactly to the order of the aspect output.
        - Also record the confidence of your prediction in range 0.0-1.0 in order of aspect output. 
        Example mapping for a review mentioning good food (7, positive) but long lines (5, negative): 
        Aspects: [7, 5]
        Sentiments: [2, 0]
        Confidences: [0.95, 0.85]
        - Output ONLY valid JSON matching the requested schema. Do not include markdown formatting like ```json.
        - If the review fits '0: no_label', sentiment should be '1: neutral'.

        {few_shot_examples}
    """

    total_rows = len(unlabeled_df)
    batch_size = (
        80  # 30,000 / 100 = 750 requests (well under the 1,500 daily threshold)
    )
    delay_between_batches = (
        5  # Keeps you safely balanced within the 5 Requests Per Minute threshold
    )

    print(
        f"Starting batch labeling for {total_rows} rows (Batch Size: {batch_size})..."
    )

    # 5. Iterate through the unlabeled data in steps of batch_size
    for start_idx in range(0, total_rows, batch_size):
        end_idx = min(start_idx + batch_size, total_rows)
        batch_df = unlabeled_df.iloc[start_idx:end_idx]

        # Build the aggregated prompt for this chunk
        user_prompt = (
            "Label this batch of items. Keep track of their absolute index values:\n\n"
        )
        for idx, row in batch_df.iterrows():
            user_prompt += f"""
            Index: {idx}
            Title: {row.get('review_title', 'No Title Found')}
            Comment: {row.get('review_comment', '')}
            Description: {row.get('description', '')}
            Breadcrumb: {row.get('breadcrumb', '')}
            Rating: {row.get('rating', '')}
            ---
            """

        try:
            # Send batch prompt to API
            response = call_model_with_retry(
                user_prompt, system_instruction, BatchResponseSchema
            )
            prediction_data = json.loads(response.text)

            # Map predictions back to the core dataframe using their explicit index values
            for pred in prediction_data.get("predictions", []):
                target_idx = pred["index"]
                if target_idx in unlabeled_df.index:
                    unlabeled_df.at[target_idx, "aspect"] = pred["aspect"]
                    unlabeled_df.at[target_idx, "sentiment"] = pred["sentiment"]
                    unlabeled_df.at[target_idx, "confidence"] = pred["confidence"]

            print(
                f"Successfully processed rows {start_idx} to {end_idx-1} ({end_idx}/{total_rows})"
            )

        except Exception as e:
            print(f"Critical error on batch parsing range {start_idx}-{end_idx-1}: {e}")
            # Mark fallback values across this broken batch chunk
            for idx in batch_df.index:
                unlabeled_df.at[idx, "aspect"] = "ERROR"
                unlabeled_df.at[idx, "sentiment"] = "ERROR"
                unlabeled_df.at[idx, "confidence"] = "ERROR"

        # Safe pacing delay to avoid 429 exceptions
        time.sleep(delay_between_batches)

    print(f"Labeling complete! Saving to Parquet...")

    # 6. Upload the final Parquet to MinIO under gold/labeled
    minio_object_name = "tripadvisor/labeled/labeled_output.parquet"
    save_dataframe_to_minio(unlabeled_df, bucket="gold", object_name=minio_object_name)
    print(f"Uploaded final labeled dataset to MinIO: gold/{minio_object_name}")


def save_dataframe_to_minio(
    df, bucket="gold", object_name="tripadvisor/labeled/labeled_output.parquet"
):
    client = get_minio_client()
    ensure_bucket(client, bucket)
    buffer = io.BytesIO()
    df.to_parquet(buffer, engine="pyarrow", index=False)
    buffer.seek(0)
    upload_bytes(
        client,
        bucket,
        object_name,
        buffer.getvalue(),
        content_type="application/octet-stream",
    )


# --- Run the function ---
if __name__ == "__main__":
    label_dataset(
        labeled_csv="./src/modeling/output_files/labeled_100_reviews.csv",
        unlabeled_df=load_data("full"),
    )
