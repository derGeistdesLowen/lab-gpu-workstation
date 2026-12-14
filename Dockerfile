# AutoDL-style PyTorch + CUDA 12.8 (RTX 50-series / Blackwell sm_120 compatible)
FROM pytorch/pytorch:2.7.0-cuda12.8-cudnn9-devel

ENV DEBIAN_FRONTEND=noninteractive
ENV TZ=Asia/Shanghai

# Switch Ubuntu apt mirror to Tsinghua for fast downloads in China
RUN if [ -f /etc/apt/sources.list.d/ubuntu.sources ]; then \
        sed -i 's|http://archive.ubuntu.com|https://mirrors.tuna.tsinghua.edu.cn|g; s|http://security.ubuntu.com|https://mirrors.tuna.tsinghua.edu.cn|g' /etc/apt/sources.list.d/ubuntu.sources; \
    elif [ -f /etc/apt/sources.list ]; then \
        sed -i 's|http://archive.ubuntu.com|https://mirrors.tuna.tsinghua.edu.cn|g; s|http://security.ubuntu.com|https://mirrors.tuna.tsinghua.edu.cn|g' /etc/apt/sources.list; \
    fi

RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-server \
    git \
    vim \
    tmux \
    htop \
    curl \
    wget \
    zip \
    unzip \
    net-tools \
    iputils-ping \
    ca-certificates \
    tzdata \
    && ln -fs /usr/share/zoneinfo/$TZ /etc/localtime \
    && dpkg-reconfigure -f noninteractive tzdata \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Configure pip Tsinghua mirror and install JupyterLab
RUN pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple && \
    pip install --no-cache-dir jupyterlab ipywidgets

# Configure OpenSSH server
RUN mkdir -p /var/run/sshd /root/.ssh && chmod 700 /root/.ssh && \
    sed -i 's/^#*PermitRootLogin.*/PermitRootLogin yes/' /etc/ssh/sshd_config && \
    sed -i 's/^#*PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config && \
    sed -i 's/^#*PubkeyAuthentication.*/PubkeyAuthentication yes/' /etc/ssh/sshd_config && \
    echo "ClientAliveInterval 60" >> /etc/ssh/sshd_config && \
    echo "ClientAliveCountMax 10" >> /etc/ssh/sshd_config

# Make Conda and CUDA available in both interactive and non-interactive SSH sessions
RUN echo 'PATH="/opt/conda/bin:/usr/local/cuda/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"' > /etc/environment && \
    ln -sf /opt/conda/bin/python /usr/local/bin/python && \
    ln -sf /opt/conda/bin/python3 /usr/local/bin/python3 && \
    ln -sf /opt/conda/bin/pip /usr/local/bin/pip && \
    ln -sf /opt/conda/bin/conda /usr/local/bin/conda && \
    ln -sf /opt/conda/bin/jupyter /usr/local/bin/jupyter && \
    echo 'export PATH="/opt/conda/bin:/usr/local/cuda/bin:$PATH"' >> /etc/profile && \
    echo 'export PATH="/opt/conda/bin:/usr/local/cuda/bin:$PATH"' >> /root/.bashrc && \
    echo 'cd /workspace 2>/dev/null || true' >> /root/.bashrc

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
COPY lab-motd.sh /etc/profile.d/lab-motd.sh
RUN sed -i 's/\r$//' /usr/local/bin/entrypoint.sh /etc/profile.d/lab-motd.sh && \
    chmod +x /usr/local/bin/entrypoint.sh /etc/profile.d/lab-motd.sh && \
    echo '[ -f /etc/profile.d/lab-motd.sh ] && source /etc/profile.d/lab-motd.sh' >> /root/.bashrc

WORKDIR /workspace
EXPOSE 22 8888

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
