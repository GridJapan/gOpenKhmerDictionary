#!/bin/bash
# T2: AWS の中継（SQS・DynamoDB・Lambda・関数 URL）を作る。2回めからは、Lambda のコードと設定だけを入れ替える。
#   bash T2/relay/deploy.sh
# 要る物: AWS CLI v2（aws configure 済み）。リージョンは AWS_REGION（既定 ap-northeast-1）。
# 中継の鍵は ~/.config/gopenkhmerdictionary/relay_key に作る（無ければ作る。リポジトリには入れない。画面にも出さない）。
set -euo pipefail
cd "$(dirname "$0")"
R="${AWS_REGION:-ap-northeast-1}"
NAME=gOpenKhmerDictionary
FN="${NAME}Relay"
ROLE="${NAME}Relay"
Q="${NAME}-jobs"
T="${NAME}-jobs"
KEYFILE="$HOME/.config/gopenkhmerdictionary/relay_key"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)

# 1. 中継の鍵
if [ ! -s "$KEYFILE" ]; then
  mkdir -p "$(dirname "$KEYFILE")"
  python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > "$KEYFILE"
  chmod 600 "$KEYFILE"
  echo "鍵を作りました: $KEYFILE"
fi

# 2. 依頼の番号の列（SQS。1日で消える。Mac が取ってから 30分は、ほかの作業役に見せない）
QURL=$(aws sqs create-queue --region "$R" --queue-name "$Q" --attributes MessageRetentionPeriod=86400,VisibilityTimeout=1800 --query QueueUrl --output text)
QARN="arn:aws:sqs:$R:$ACCOUNT:$Q"

# 3. 依頼と結果の表（DynamoDB。expiresAt で 1日後に消える）
if ! aws dynamodb describe-table --region "$R" --table-name "$T" >/dev/null 2>&1; then
  aws dynamodb create-table --region "$R" --table-name "$T" --attribute-definitions AttributeName=jobId,AttributeType=S \
    --key-schema AttributeName=jobId,KeyType=HASH --billing-mode PAY_PER_REQUEST >/dev/null
  aws dynamodb wait table-exists --region "$R" --table-name "$T"
  aws dynamodb update-time-to-live --region "$R" --table-name "$T" --time-to-live-specification Enabled=true,AttributeName=expiresAt >/dev/null
fi
TARN="arn:aws:dynamodb:$R:$ACCOUNT:table/$T"

# 4. Lambda の実行ロール（ログを書く・SQS に入れる・表を読み書きする だけ）
if ! aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROLE" --assume-role-policy-document file://../trust_policy.json >/dev/null
  aws iam attach-role-policy --role-name "$ROLE" --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  sleep 10
fi
aws iam put-role-policy --role-name "$ROLE" --policy-name relay --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"sqs:SendMessage\",\"Resource\":\"$QARN\"},{\"Effect\":\"Allow\",\"Action\":[\"dynamodb:GetItem\",\"dynamodb:PutItem\"],\"Resource\":\"$TARN\"}]}"
ROLE_ARN=$(aws iam get-role --role-name "$ROLE" --query Role.Arn --output text)

# 5. Lambda（中継の本体）
ZIP=$(mktemp -d)/relay.zip
python3 -c "import zipfile,sys; z=zipfile.ZipFile(sys.argv[1],'w',zipfile.ZIP_DEFLATED); z.write('lambda_function.py','lambda_function.py'); z.close()" "$ZIP"
ENV="Variables={QUEUE_URL=$QURL,TABLE=$T,RELAY_KEY=$(cat "$KEYFILE")}"
if aws lambda get-function --region "$R" --function-name "$FN" >/dev/null 2>&1; then
  aws lambda update-function-code --region "$R" --function-name "$FN" --zip-file "fileb://$ZIP" >/dev/null
  aws lambda wait function-updated --region "$R" --function-name "$FN"
  aws lambda update-function-configuration --region "$R" --function-name "$FN" --timeout 30 --environment "$ENV" >/dev/null
else
  for i in 1 2 3 4 5 6; do
    if aws lambda create-function --region "$R" --function-name "$FN" --runtime python3.13 --architectures arm64 \
        --handler lambda_function.lambda_handler --memory-size 256 --timeout 30 --role "$ROLE_ARN" \
        --zip-file "fileb://$ZIP" --environment "$ENV" >/dev/null 2>&1; then break; fi
    echo "ロールが見えるのを待っています（$i）"; sleep 10
  done
  aws lambda wait function-active --region "$R" --function-name "$FN"
  # 同時に動く数の上限（大量に呼ばれても料金が増えすぎないように）
  # アカウントの同時実行の上限が小さい（新しいアカウントは 10）と、枠を取れずに断られる。そのときは枠を付けずに進む
  aws lambda put-function-concurrency --region "$R" --function-name "$FN" --reserved-concurrent-executions 2 >/dev/null 2>&1 \
    || echo "注意: 同時に動く数の枠（2）を付けられませんでした（アカウントの上限が小さいため）。枠なしで進みます"
fi
aws lambda wait function-updated --region "$R" --function-name "$FN"

# 6. 関数 URL（入口の認証は鍵 x-api-key で、Lambda の中で見る）
if ! aws lambda get-function-url-config --region "$R" --function-name "$FN" >/dev/null 2>&1; then
  aws lambda create-function-url-config --region "$R" --function-name "$FN" --auth-type NONE >/dev/null
  aws lambda add-permission --region "$R" --function-name "$FN" --statement-id FunctionUrlPublic --action lambda:InvokeFunctionUrl \
    --principal "*" --function-url-auth-type NONE >/dev/null
  aws lambda add-permission --region "$R" --function-name "$FN" --statement-id FunctionUrlInvoke --action lambda:InvokeFunction \
    --principal "*" --invoked-via-function-url >/dev/null
fi
URL=$(aws lambda get-function-url-config --region "$R" --function-name "$FN" --query FunctionUrl --output text)
echo "中継の URL: $URL"
echo "SQS: $QURL"
echo "Mac の作業役: KH_T2_QUEUE_URL=$QURL uv run --with boto3 python T2/worker.py"
