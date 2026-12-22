FROM apify/actor-python:3.12

WORKDIR /usr/src/app

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY . ./

RUN python -m compileall -q src

CMD ["python3", "-m", "src.main"]
